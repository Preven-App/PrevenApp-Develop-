from pathlib import Path

from django.core.exceptions import ValidationError


MAX_CHAT_ATTACHMENT_SIZE = 5 * 1024 * 1024
CHAT_ATTACHMENT_TYPES = {
    '.pdf': ('application/pdf',),
    '.jpg': ('image/jpeg',),
    '.jpeg': ('image/jpeg',),
    '.png': ('image/png',),
    '.webp': ('image/webp',),
}


def validate_chat_attachment(upload):
    extension = Path(upload.name).suffix.lower()
    declared_type = (getattr(upload, 'content_type', '') or '').lower()
    if extension not in CHAT_ATTACHMENT_TYPES:
        raise ValidationError('Adjunta solo archivos PDF, JPG, PNG o WEBP.')
    if upload.size > MAX_CHAT_ATTACHMENT_SIZE:
        raise ValidationError('El archivo no puede superar los 5 MB.')
    if declared_type not in CHAT_ATTACHMENT_TYPES[extension]:
        raise ValidationError('El tipo MIME del archivo no coincide con su extensión.')

    original_position = upload.tell()
    upload.seek(0)
    header = upload.read(16)
    upload.seek(original_position)
    valid_signature = (
        extension == '.pdf' and header.startswith(b'%PDF-')
        or extension in ('.jpg', '.jpeg') and header.startswith(b'\xff\xd8\xff')
        or extension == '.png' and header.startswith(b'\x89PNG\r\n\x1a\n')
        or extension == '.webp' and header.startswith(b'RIFF') and header[8:12] == b'WEBP'
    )
    if not valid_signature:
        raise ValidationError('El contenido real del archivo no coincide con el tipo declarado.')
