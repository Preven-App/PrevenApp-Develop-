from django.conf import settings
from django.core.files.storage import FileSystemStorage
from django.utils.deconstruct import deconstructible


@deconstructible
class PrivateProfessionalDocumentStorage(FileSystemStorage):
    def __init__(self):
        super().__init__(
            location=settings.BASE_DIR / 'private_professional_documents',
            base_url='/private-professional-documents/',
            file_permissions_mode=0o600,
            directory_permissions_mode=0o700,
        )
