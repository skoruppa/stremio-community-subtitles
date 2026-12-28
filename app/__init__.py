"""Async Quart application factory"""
import os
import logging
from quart import Quart, request
from .extensions import init_async_db, auth_manager, init_cors, cache, csrf, babel, init_cache
from config import get_config


def create_app():
    """Create and configure the Quart application."""
    app = Quart(
        __name__,
        instance_relative_config=True,
        template_folder='../templates',
        static_folder='../static'
    )

    app.config.from_object(get_config())
    os.makedirs(app.instance_path, exist_ok=True)

    # Cloudinary
    if app.config.get('STORAGE_BACKEND') == 'cloudinary':
        import cloudinary
        if (app.config.get('CLOUDINARY_CLOUD_NAME') and
                app.config.get('CLOUDINARY_API_KEY') and
                app.config.get('CLOUDINARY_API_SECRET')):
            cloudinary.config(
                cloud_name=app.config['CLOUDINARY_CLOUD_NAME'],
                api_key=app.config['CLOUDINARY_API_KEY'],
                api_secret=app.config['CLOUDINARY_API_SECRET'],
                secure=True
            )
            app.logger.info("Cloudinary configured.")

    logging.basicConfig(level=logging.DEBUG if app.config['DEBUG'] else logging.WARNING)
    app.logger.setLevel(logging.DEBUG if app.config['DEBUG'] else logging.WARNING)

    # Better Stack
    if app.config.get('USE_BETTERSTACK') and app.config.get('BETTERSTACK_SOURCE_TOKEN'):
        try:
            from logtail import LogtailHandler
            handler = LogtailHandler(
                source_token=app.config['BETTERSTACK_SOURCE_TOKEN'],
                host=app.config.get('BETTERSTACK_HOST', 'https://in.logs.betterstack.com')
            )
            app.logger.addHandler(handler)
            app.logger.info("Better Stack logging enabled")
        except Exception as e:
            app.logger.warning(f"Failed to setup Better Stack: {e}")
    
    init_async_db(app)
    
    # Auto-migrate schema: add missing columns so selfhosters don't need
    # manual ALTER TABLE after updates. Runs once at startup, safe to call
    # repeatedly (checks column existence before adding).
    try:
        from .schema_migrate import run_auto_migrations
        run_auto_migrations(app.config['SQLALCHEMY_DATABASE_URI'])
    except Exception as e:
        app.logger.warning(f"Auto-migration check failed (non-fatal): {e}")
    
    init_cache(app)
    auth_manager.init_app(app)
    csrf.init_app(app)
    init_cors(app)
    
    # Locale selector for babel
    def get_locale():
        lang = request.cookies.get('lang')
        if not lang:
            lang = request.accept_languages.best_match(app.config['LANGUAGES'])
        # Normalize: browser may send 'pl-pl', we need 'pl'
        if lang and '-' in lang:
            lang = lang.split('-')[0]
        return lang
    
    babel.init_app(app, locale_selector=get_locale)

    # Initialize anime mapping database
    try:
        from .lib.anime_mapping import update_database
        update_database()
    except Exception as e:
        app.logger.warning(f"Could not initialize anime mapping database: {e}")

    try:
        from .providers import init_providers
        init_providers(app)
    except Exception as e:
        app.logger.warning(f"Could not initialize providers: {e}")

    # Pre-compute available languages and static file versions (once at startup)
    _available_languages = ['en']
    translations_dir = os.path.join(os.path.dirname(__file__), '..', 'translations')
    for lang_code in app.config.get('LANGUAGES', []):
        if lang_code == 'en':
            continue
        mo_file = os.path.join(translations_dir, lang_code, 'LC_MESSAGES', 'messages.mo')
        if os.path.exists(mo_file) and os.path.getsize(mo_file) > 700:
            _available_languages.append(lang_code)

    _static_versions = {}
    css_path = os.path.join(app.static_folder, 'css', 'style.css')
    _static_versions['css'] = int(os.path.getmtime(css_path)) if os.path.exists(css_path) else 0
    js_files = ['utils.js', 'account_settings.js', 'voting.js', 'upload.js']
    _static_versions['js'] = {}
    for js_file in js_files:
        js_path = os.path.join(app.static_folder, 'js', js_file)
        _static_versions['js'][js_file] = int(os.path.getmtime(js_path)) if os.path.exists(js_path) else 0

    from .routes.auth import auth_bp
    from .routes.main import main_bp
    from .routes.manifest import manifest_bp
    from .routes.subtitles import subtitles_bp
    from .routes.content import content_bp
    from .routes.upload import upload_bp
    from .routes.providers import providers_bp
    from .routes.language import language_bp
    from .routes.internal import internal_bp

    app.register_blueprint(auth_bp)
    app.register_blueprint(main_bp)
    app.register_blueprint(manifest_bp)
    app.register_blueprint(subtitles_bp)
    app.register_blueprint(content_bp)
    app.register_blueprint(upload_bp)
    app.register_blueprint(providers_bp)
    app.register_blueprint(language_bp)
    app.register_blueprint(internal_bp)

    @app.errorhandler(404)
    async def not_found(error):
        from quart import render_template
        from quart_babel import gettext as _t
        return await render_template('errors/error.html',
            error_code=404,
            error_title=_t('Page Not Found'),
            error_message=_t('The page you are looking for does not exist or has been removed.')
        ), 404

    @app.errorhandler(403)
    async def forbidden(error):
        from quart import render_template
        from quart_babel import gettext as _t
        return await render_template('errors/error.html',
            error_code=403,
            error_title=_t('Access Denied'),
            error_message=_t('You do not have permission to access this page.')
        ), 403

    @app.errorhandler(500)
    async def internal_error(error):
        from quart import render_template
        from quart_babel import gettext as _t
        return await render_template('errors/error.html',
            error_code=500,
            error_title=_t('Server Error'),
            error_message=_t('Something went wrong on our end. Please try again later.')
        ), 500

    @app.errorhandler(413)
    async def request_entity_too_large(error):
        max_mb = app.config.get('MAX_CONTENT_LENGTH', 15 * 1024 * 1024) // (1024 * 1024)
        from quart import request, flash, redirect, url_for
        await flash(f'File too large. Maximum upload size is {max_mb} MB.', 'danger')
        referrer = request.referrer
        if referrer:
            return redirect(referrer)
        return redirect(url_for('main.index'))

    @app.after_request
    async def cache_versioned_static(response):
        if request.path.startswith('/static/') and response.status_code in (200, 304):
            if 'v' in request.args or request.path.startswith('/static/vendor/'):
                response.headers['Cache-Control'] = 'public, max-age=31536000, immutable'
        return response

    from .lib.http import close_http_session
    app.after_serving(close_http_session)

    os.makedirs(app.config['UPLOAD_FOLDER'], exist_ok=True)

    # Register custom Jinja filters
    from .routes.utils import sanitize_filename
    from .lib.metadata import resize_poster
    app.jinja_env.filters['poster'] = resize_poster
    app.jinja_env.filters['sanitize_filename'] = lambda s: sanitize_filename(s) or ''
    
    import base64
    app.jinja_env.filters['b64encode'] = lambda s: base64.urlsafe_b64encode(str(s).encode()).decode().rstrip('=') if s else ''

    @app.context_processor
    def inject_globals():
        import datetime
        from .version import VERSION
        return {
            'current_year': datetime.datetime.utcnow().year,
            'app_version': VERSION,
            'registration_enabled': not app.config.get('DISABLE_REGISTRATION', False),
        }

    @app.context_processor
    def inject_providers():
        try:
            from .providers.registry import ProviderRegistry
            return {
                'get_all_providers': ProviderRegistry.get_all,
                'get_provider': ProviderRegistry.get
            }
        except:
            return {
                'get_all_providers': lambda: [],
                'get_provider': lambda x: None
            }
    
    @app.context_processor
    async def inject_user():
        from quart_auth import current_user
        try:
            is_auth = await current_user.is_authenticated
        except:
            is_auth = False
        
        if is_auth:
            from .models import User, Subtitle, UserSubtitleSelection, SubtitleVote
            from sqlalchemy import select, func
            from .extensions import async_session_maker
            async with async_session_maker() as session:
                # Single query: fetch user + all three counts via scalar subqueries
                uid = current_user.auth_id
                stmt = select(
                    User,
                    select(func.count()).where(Subtitle.uploader_id == uid).correlate(None).scalar_subquery().label('uploaded_count'),
                    select(func.count()).where(UserSubtitleSelection.user_id == uid).correlate(None).scalar_subquery().label('selections_count'),
                    select(func.count()).where(SubtitleVote.user_id == uid).correlate(None).scalar_subquery().label('votes_count'),
                ).filter(User.id == uid)
                
                row = (await session.execute(stmt)).first()
                if row:
                    return {
                        'user': row[0],
                        'uploaded_count': row[1] or 0,
                        'selections_count': row[2] or 0,
                        'votes_count': row[3] or 0,
                    }
        return {'user': None, 'uploaded_count': 0, 'selections_count': 0, 'votes_count': 0}
    
    @app.context_processor
    def inject_language_info():
        import os
        lang_map = {
            'en': {'flag': '🇬🇧', 'name': 'English'},
            'pl': {'flag': '🇵🇱', 'name': 'Polski'},
            'es': {'flag': '🇪🇸', 'name': 'Español'},
            'fr': {'flag': '🇫🇷', 'name': 'Français'},
            'de': {'flag': '🇩🇪', 'name': 'Deutsch'},
            'it': {'flag': '🇮🇹', 'name': 'Italiano'},
            'pt': {'flag': '🇵🇹', 'name': 'Português'},
            'pt_BR': {'flag': '🇧🇷', 'name': 'Português (BR)'},
            'ru': {'flag': '🇷🇺', 'name': 'Русский'},
            'ja': {'flag': '🇯🇵', 'name': '日本語'},
            'zh': {'flag': '🇨🇳', 'name': '中文'},
            'tr': {'flag': '🇹🇷', 'name': 'Türkçe'},
            'ar': {'flag': '🇸🇦', 'name': 'العربية'},
            'he': {'flag': '🇮🇱', 'name': 'עברית'},
            'vi': {'flag': '🇻🇳', 'name': 'Tiếng Việt'},
            'ro': {'flag': '🇷🇴', 'name': 'Română'}
        }
        
        # Use same logic as get_locale()
        current_lang = request.cookies.get('lang')
        if not current_lang:
            current_lang = request.accept_languages.best_match(_available_languages) or 'en'
        
        return {
            'language_map': lang_map,
            'current_language': current_lang,
            'supported_languages': _available_languages,
            'css_version': _static_versions.get('css', 0),
            'js_versions': _static_versions.get('js', {}),
        }

    return app
