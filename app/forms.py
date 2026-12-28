from quart_wtf import QuartForm
from wtforms import StringField, PasswordField, BooleanField, SubmitField, SelectMultipleField
from wtforms.validators import DataRequired, Email, EqualTo, Length
from .models import User
from .languages import LANGUAGES
from quart_babel import gettext as _, lazy_gettext as _l


class LoginForm(QuartForm):
    email = StringField(_l('Email'), validators=[DataRequired(), Email()])
    password = PasswordField(_l('Password'), validators=[DataRequired()])
    remember_me = BooleanField(_l('Remember Me'))
    submit = SubmitField(_l('Sign In'))


class RegistrationForm(QuartForm):
    username = StringField(_l('Username'), validators=[DataRequired(), Length(min=3, max=80)])
    email = StringField(_l('Email'), validators=[DataRequired(), Email(), Length(max=120)])
    password = PasswordField(_l('Password'), validators=[DataRequired(), Length(min=8)])
    password2 = PasswordField(_l('Confirm Password'), validators=[DataRequired(), EqualTo('password')])
    preferred_languages = SelectMultipleField(_l('Preferred Subtitle Languages'), choices=LANGUAGES, validators=[DataRequired()])
    submit = SubmitField(_l('Register'))

    async def async_validate(self):
        """Async validation for database checks"""
        from sqlalchemy import select
        from .extensions import async_session_maker
        
        async with async_session_maker() as session:
            # Check username
            result = await session.execute(select(User).filter_by(username=self.username.data))
            if result.scalar_one_or_none():
                self.username.errors.append(_('Username already taken. Please choose a different one.'))
                return False
            
            # Check email
            result = await session.execute(select(User).filter_by(email=self.email.data))
            if result.scalar_one_or_none():
                self.email.errors.append(_('Email already registered. Please use a different email or sign in.'))
                return False
        
        return True


class ChangePasswordForm(QuartForm):
    current_password = PasswordField(_l('Current Password'), validators=[DataRequired()])
    new_password = PasswordField(_l('New Password'), validators=[DataRequired(), Length(min=8)])
    confirm_password = PasswordField(_l('Confirm New Password'), validators=[DataRequired(), EqualTo('new_password')])
    submit = SubmitField(_l('Change Password'))


class ResetPasswordRequestForm(QuartForm):
    email = StringField(_l('Email'), validators=[DataRequired(), Email()])
    submit = SubmitField(_l('Request Password Reset'))


class ResetPasswordForm(QuartForm):
    password = PasswordField(_l('New Password'), validators=[DataRequired(), Length(min=8)])
    password2 = PasswordField(_l('Confirm Password'), validators=[DataRequired(), EqualTo('password')])
    submit = SubmitField(_l('Reset Password'))


class LanguagePreferenceForm(QuartForm):
    preferred_languages = SelectMultipleField(_l('Preferred Subtitle Languages'), choices=LANGUAGES, validators=[DataRequired()])
    submit_language = SubmitField(_l('Update Preference'))


class OpenSubtitlesLoginForm(QuartForm):
    use_opensubtitles = BooleanField(_l('Use OpenSubtitles Integration'))
    opensubtitles_username = StringField(
        _l('OpenSubtitles Username'), 
        validators=[DataRequired(), Length(max=255)],
        render_kw={'placeholder': _l('Your OpenSubtitles.com Username'),
                   'autocomplete': 'off'}
    )
    opensubtitles_password = PasswordField(
        _l('OpenSubtitles Password'), 
        validators=[DataRequired(), Length(max=255)],
        render_kw={'placeholder': _l('Your OpenSubtitles.com Password'),
                   'autocomplete': 'off'}
    )
    submit_opensubtitles = SubmitField(_l('Save OpenSubtitles Settings'))
