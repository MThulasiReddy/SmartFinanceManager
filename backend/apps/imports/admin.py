from django.contrib import admin

from .models import ImportBatch, ImportRow, ImportSheetPreview

admin.site.register(ImportBatch)
admin.site.register(ImportSheetPreview)
admin.site.register(ImportRow)
