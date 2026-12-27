"""Names for the language codes exposed by Scryfall card printings."""
LANGUAGE_NAMES = {'ar': ('Arabic', 'Árabe'), 'de': ('German', 'Alemán'), 'dw': ('Dwarvish', 'Enano'), 'en': ('English', 'Inglés'), 'es': ('Spanish', 'Español'), 'fr': ('French', 'Francés'), 'grc': ('Ancient Greek', 'Griego antiguo'), 'he': ('Hebrew', 'Hebreo'), 'it': ('Italian', 'Italiano'), 'ja': ('Japanese', 'Japonés'), 'ko': ('Korean', 'Coreano'), 'la': ('Latin', 'Latín'), 'ph': ('Phyrexian', 'Fírexiano'), 'pt': ('Portuguese', 'Portugués'), 'qya': ('Quenya', 'Quenya'), 'ru': ('Russian', 'Ruso'), 'sa': ('Sanskrit', 'Sánscrito'), 'tlh': ('Klingon', 'Klingon'), 'zhs': ('Simplified Chinese', 'Chino simplificado'), 'zht': ('Traditional Chinese', 'Chino tradicional')}

def language_name(code: str, app_language: str='en') -> str:
    english, spanish = LANGUAGE_NAMES.get(code.lower(), (code.upper(), code.upper()))
    return english if app_language == 'en' else spanish
