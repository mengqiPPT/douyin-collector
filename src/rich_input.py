"""聊天输入附件、图片与语音的安全预处理。"""

from __future__ import annotations

import base64
import csv
import io
import json
import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable
from xml.etree import ElementTree

from src.config import Settings
from src.llm import request_qwen_audio_transcription, request_qwen_image_description


MAX_FILE_BYTES = 8 * 1024 * 1024
MAX_AUDIO_BYTES = 10 * 1024 * 1024
MAX_CONTEXT_CHARS = 32_000
MAX_MESSAGE_CHARS = 12_000
MAX_ATTACHMENTS = 5
MAX_DOCX_XML_BYTES = 4 * 1024 * 1024
MAX_PDF_PAGES = 30


@dataclass(frozen=True)
class AttachmentPayload:
    name: str
    mime_type: str
    data: bytes


@dataclass(frozen=True)
class RichInputResult:
    message: str
    context: str
    attachment_names: tuple[str, ...]
    used_voice: bool


def _decode_text(data: bytes) -> str:
    for encoding in ("utf-8-sig", "utf-8", "gb18030"):
        try:
            return data.decode(encoding)
        except UnicodeDecodeError:
            continue
    return data.decode("utf-8", errors="replace")


def _extract_docx(data: bytes) -> str:
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        if archive.getinfo("word/document.xml").file_size > MAX_DOCX_XML_BYTES:
            raise ValueError("Word 正文过大，请拆分文档后重新上传。")
        document = archive.read("word/document.xml")
    try:
        root = ElementTree.fromstring(document)
    except ElementTree.ParseError as exc:
        raise ValueError("Word 正文无法解析。") from exc
    texts = [node.text for node in root.iter() if node.tag.endswith("}t") and node.text]
    return "\n".join(texts)


def _extract_pdf(data: bytes) -> str:
    from pypdf import PdfReader
    from pypdf.errors import PdfReadError

    try:
        reader = PdfReader(io.BytesIO(data))
        if len(reader.pages) > MAX_PDF_PAGES:
            raise ValueError("PDF 超过 30 页，请拆分文档后重新上传。")
        return "\n".join((page.extract_text() or "").strip() for page in reader.pages)
    except PdfReadError as exc:
        raise ValueError("PDF 无法解析，请确认文件未损坏。") from exc


def _extract_tabular_text(data: bytes, suffix: str) -> str:
    decoded = _decode_text(data)
    if suffix not in {".csv", ".tsv"}:
        return decoded
    delimiter = "\t" if suffix == ".tsv" else ","
    rows = csv.reader(io.StringIO(decoded), delimiter=delimiter)
    return "\n".join(" | ".join(cell.strip() for cell in row) for row in rows)


def _data_url(payload: AttachmentPayload) -> str:
    mime = payload.mime_type or "application/octet-stream"
    encoded = base64.b64encode(payload.data).decode("ascii")
    return f"data:{mime};base64,{encoded}"


def _qwen_provider(model_settings: Iterable[Settings]) -> Settings | None:
    return next(
        (item for item in model_settings if item.llm_plugin_key == "model.qwen"),
        None,
    )


def prepare_rich_input(
    text: str,
    *,
    files: Iterable[AttachmentPayload] = (),
    audio: AttachmentPayload | None = None,
    model_settings: Iterable[Settings] = (),
) -> RichInputResult:
    """把附件变成模型上下文；聊天记录只显示原话与附件名。"""
    models = list(model_settings)
    qwen = _qwen_provider(models)
    display_text = str(text).strip()
    if len(display_text) > MAX_MESSAGE_CHARS:
        raise ValueError("文字内容过长，请控制在 12000 字以内。")
    attachments = list(files)
    if len(attachments) > MAX_ATTACHMENTS:
        raise ValueError("每次最多上传 5 个附件。")
    for payload in attachments:
        if len(payload.data) > MAX_FILE_BYTES:
            raise ValueError(f"附件“{payload.name}”超过 8MB，请压缩后重新发送。")
    context_parts: list[str] = []
    names: list[str] = []
    used_voice = False

    if audio is not None:
        if len(audio.data) > MAX_AUDIO_BYTES:
            raise ValueError("录音超过 10MB，请缩短后重新发送。")
        if qwen is None:
            raise ValueError("语音输入需要部署方启用千问语音识别服务。")
        transcript, error = request_qwen_audio_transcription(qwen, _data_url(audio))
        if transcript is None:
            raise ValueError(f"语音没有转写成功（{error}）。")
        used_voice = True
        display_text = f"{display_text}\n{transcript}".strip()

    for payload in attachments:
        suffix = Path(payload.name).suffix.lower()
        names.append(payload.name)
        try:
            if suffix in {".txt", ".md", ".csv", ".tsv", ".json"}:
                extracted = _extract_tabular_text(payload.data, suffix)
            elif suffix == ".docx":
                extracted = _extract_docx(payload.data)
            elif suffix == ".pdf":
                extracted = _extract_pdf(payload.data)
            elif suffix in {".jpg", ".jpeg", ".png", ".webp"}:
                if qwen is None:
                    raise ValueError("图片理解需要部署方启用千问视觉模型。")
                extracted, error = request_qwen_image_description(
                    qwen,
                    _data_url(payload),
                    "读取这张图片中与当前项目有关的事实、数据、文字和可作为成果证据的内容。不要猜测看不清的部分。",
                )
                if extracted is None:
                    raise ValueError(error)
            else:
                raise ValueError("暂不支持这种文件格式")
        except (OSError, KeyError, ValueError, zipfile.BadZipFile) as exc:
            raise ValueError(f"附件“{payload.name}”读取失败：{exc}") from exc
        cleaned = str(extracted).strip()
        if not cleaned:
            raise ValueError(f"附件“{payload.name}”没有提取到可读内容。")
        context_parts.append(f"【附件：{payload.name}】\n{cleaned}")

    if not display_text and names:
        display_text = "请结合我上传的资料，帮我整理当前项目并告诉我下一步。"
    if not display_text:
        raise ValueError("请输入内容、录一段语音，或添加至少一个附件。")
    if names:
        display_text += "\n\n已添加附件：" + "、".join(names)
    context = "\n\n".join(context_parts)
    if len(context) > MAX_CONTEXT_CHARS:
        context = context[:MAX_CONTEXT_CHARS] + "\n\n（附件内容较长，已截取前 32000 字）"
    return RichInputResult(
        message=display_text,
        context=context,
        attachment_names=tuple(names),
        used_voice=used_voice,
    )

