from django.contrib.admin.views.decorators import staff_member_required
from django.shortcuts import render


@staff_member_required
def console_page(request):
    return render(request, "console.html")
