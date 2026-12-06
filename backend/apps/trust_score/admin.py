from django.contrib import admin

from .models import CustomerTrustScore, TrustScoreHistory

admin.site.register(CustomerTrustScore)
admin.site.register(TrustScoreHistory)
