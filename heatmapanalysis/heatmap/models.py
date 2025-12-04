# models.py
import uuid
from django.db import models

class UploadedPDF(models.Model):
    guid_id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    file = models.FileField(upload_to='uploads/', max_length=500)
    uploaded_at = models.DateTimeField(auto_now_add=True)
    file_hash = models.CharField(max_length=64, blank=True)  # To store SHA-256 hash for duplicate checking

    def save(self, *args, **kwargs):
        # Calculate file hash before saving
        if self.file and not self.file_hash:
            import hashlib
            self.file.seek(0)
            file_content = self.file.read()
            self.file_hash = hashlib.sha256(file_content).hexdigest()
            self.file.seek(0)  # Reset file pointer
        super().save(*args, **kwargs)

class ConvertedImage(models.Model):
    guid_id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    pdf = models.ForeignKey(UploadedPDF, related_name='images', on_delete=models.CASCADE)
    image = models.ImageField(upload_to='converted/')
    processed_image = models.ImageField(upload_to='processed/') 
    page_number = models.IntegerField()

class HeatmapLegend(models.Model):
    guid_id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    image_name = models.CharField(max_length=255)
    extracted_text = models.TextField()
    color_mapping = models.JSONField()

    def __str__(self):
        return f"Legend for {self.image_name}"