from django import forms
from django.contrib.auth.forms import UserCreationForm
from django.core.exceptions import ValidationError
from .models import Ticket, User
from .services import busy_workers


class StudentRegistrationForm(UserCreationForm):
    email = forms.EmailField(required=True, label='School email')

    class Meta(UserCreationForm.Meta):
        model = User
        fields = ('username', 'first_name', 'email')

    def clean_email(self):
        email = self.cleaned_data['email'].strip().lower()
        domain = email.rsplit('@', 1)[-1]
        if not domain.endswith('.edu'):
            raise ValidationError('Use a school email address ending in .edu.')
        return email

    def save(self, commit=True):
        user = super().save(commit=False)
        user.email = self.cleaned_data['email']
        # Public registration can only create student/requester accounts.
        user.role = User.Role.REQUESTER
        user.is_staff = False
        user.is_superuser = False
        if commit:
            user.save()
        return user

class ReportForm(forms.Form):
    location = forms.CharField(min_length=3, max_length=100, strip=True, label='Building and room',
                                widget=forms.TextInput(attrs={'placeholder': 'e.g. Library, Room 204'}))
    category = forms.ChoiceField(choices=Ticket.Category.choices)
    description = forms.CharField(min_length=10, max_length=1000, widget=forms.Textarea(attrs={'rows': 5}),
                                  help_text='Describe the problem and where to find it. Use fictional data for this demo.')

class ActionForm(forms.Form):
    version = forms.IntegerField(min_value=1, widget=forms.HiddenInput)

class AssignForm(ActionForm):
    worker = forms.ModelChoiceField(queryset=User.objects.filter(role=User.Role.WORKER, is_active=True), empty_label='Choose a worker')

    def __init__(self, *args, ticket=None, **kwargs):
        super().__init__(*args, **kwargs)
        if ticket is not None:
            # Label only. The server-side rule in services.update_ticket is what blocks the assignment.
            busy = busy_workers(exclude_ticket=ticket)
            self.fields['worker'].label_from_instance = lambda u: (
                f'{u.username} (busy on FT-{busy[u.pk]:04d})' if u.pk in busy else u.username)

class PriorityForm(ActionForm):
    priority = forms.ChoiceField(choices=Ticket.Priority.choices)

class ResolveForm(ActionForm):
    resolution_note = forms.CharField(min_length=10, max_length=1000, label='Resolution note',
                                      widget=forms.Textarea(attrs={'rows': 3}), help_text='Explain the repair in at least 10 characters.')
