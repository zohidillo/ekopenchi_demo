from django.utils.translation import gettext, gettext_lazy
from django import forms
from django.contrib.auth.forms import AuthenticationForm
from django.contrib.auth import authenticate
from src.apps.core.forms.base import UzbekErrorsMixin


LOGIN_ERROR = gettext_lazy("Login yoki parol noto'g'ri")


class CustomLoginForm(UzbekErrorsMixin, AuthenticationForm):
    username = forms.CharField(widget=forms.TextInput(attrs={'class': 'input input-bordered w-full', 'placeholder': 'username'}))
    password = forms.CharField(widget=forms.PasswordInput(attrs={'class': 'input input-bordered w-full', 'placeholder': gettext_lazy('Password')}))

    def clean(self):
        username = self.cleaned_data.get('username')
        password = self.cleaned_data.get('password')

        if username and password:
            self.user_cache = authenticate(self.request, username=username, password=password)
            if self.user_cache is None:
                raise forms.ValidationError(LOGIN_ERROR)
            elif not self.user_cache.is_active:
                raise forms.ValidationError(gettext("Bu foydalanuvchi o'chirib qo'yilgan. Administratorga murojaat qiling."))
        return self.cleaned_data
