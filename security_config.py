"""
Security Configuration for Focus Group PersonasV2
Centralized security settings and constants.
"""

from typing import Set, Dict, Any
import os

# Application version and metadata
APP_VERSION = "PersonasV2-Secure-1.0"
SECURITY_VERSION = "2024.08.19"

# File upload security
MAX_FILE_SIZE = 5 * 1024 * 1024  # 5MB
MAX_JSON_DEPTH = 20
MAX_JSON_KEYS = 1000
MAX_STRING_LENGTH = 10000  # 10KB per string in JSON

# Token resolution security
MAX_RECURSION_DEPTH = 10
MAX_TOKEN_LENGTH = 1000
MAX_TOTAL_EXPANSIONS = 100

# Transcript security
MAX_TRANSCRIPT_SIZE = 10_000  # Max rows
MAX_FIELD_LENGTH = 5000  # Max length per field

# Web request security
ALLOWED_SCHEMES: Set[str] = {'http', 'https'}
BLOCKED_HOSTS: Set[str] = {
    # Local and private networks
    'localhost', '127.0.0.1', '0.0.0.0', '::1',
    '10.', '192.168.', '172.16.', '172.17.', '172.18.',
    '172.19.', '172.20.', '172.21.', '172.22.', '172.23.',
    '172.24.', '172.25.', '172.26.', '172.27.', '172.28.',
    '172.29.', '172.30.', '172.31.',
    '169.254.',  # Link-local addresses
    
    # Cloud metadata endpoints
    'metadata.google.internal',  # GCP
    '169.254.169.254',          # AWS/Azure
    'metadata.azure.com',       # Azure
    
    # Suspicious domains
    'admin.', 'config.', 'internal.', 'staging.',
    'test.', 'dev.', 'debug.'
}

SUSPICIOUS_HOSTNAME_PATTERNS = [
    r'.*\.internal$',
    r'.*\.local$', 
    r'.*metadata.*',
    r'.*admin.*',
    r'.*config.*',
    r'.*debug.*',
    r'.*test.*\..*'
]

MAX_CONTENT_LENGTH = 50000  # 50KB for web content
REQUEST_TIMEOUT = 10
MAX_REDIRECTS = 3

# API security
MAX_RETRIES = 3
BASE_DELAY = 1.0
MAX_DELAY = 60.0
API_TIMEOUT = 30
MAX_TOKENS_PER_REQUEST = 1000

# Persona validation
MAX_PERSONAS = 20
MAX_PERSONA_NAME_LENGTH = 50
MAX_PERSONA_BIO_LENGTH = 500
MAX_PERSONA_TONE_LENGTH = 100
VALID_NAME_PATTERN = r'^[a-zA-Z][a-zA-Z0-9\s-_]*$'

# Plan validation
MAX_SECTIONS = 50
MAX_STEPS_PER_SECTION = 100
MAX_SECTION_NAME_LENGTH = 200
MAX_STEP_CONTENT_LENGTH = 5000

VALID_STEP_TYPES = {
    'question', 'round_robin', 'open_probe', 
    'targeted_probe', 'reaction_rounds', 
    'read_script', 'moderator_prompt'
}

# CSV injection prevention
CSV_DANGEROUS_PREFIXES = ['=', '+', '-', '@', '\t', '\r']

# Content sanitization patterns
SCRIPT_PATTERNS = [
    r'<script[^>]*>.*?</script>',
    r'<style[^>]*>.*?</style>',
    r'javascript:',
    r'data:',
    r'vbscript:',
    r'on\w+\s*='  # Event handlers like onclick, onload, etc.
]

# Environment variable validation
REQUIRED_ENV_VARS = ['OPENAI_API_KEY', 'TAVILY_API_KEY']
OPTIONAL_ENV_VARS = ['MODERATOR_NAME', 'AGENCY_NAME', 'TOPIC', 'BRAND', 'PRODUCT']

# Security headers for requests
SECURE_HEADERS = {
    'User-Agent': 'FocusGroup-Bot/1.0',
    'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8',
    'Accept-Language': 'en-US,en;q=0.5',
    'Accept-Encoding': 'gzip, deflate',
    'Connection': 'keep-alive',
    'Sec-Fetch-Dest': 'document',
    'Sec-Fetch-Mode': 'navigate',
    'Sec-Fetch-Site': 'none'
}

# Logging configuration
SECURITY_LOG_LEVEL = 'INFO'
SECURITY_LOG_FORMAT = '%(asctime)s - %(name)s - %(levelname)s - [SECURITY] %(message)s'

# Rate limiting (requests per minute)
RATE_LIMITS = {
    'openai_api': 60,
    'tavily_api': 100,
    'file_uploads': 10,
    'persona_saves': 5
}

# Content validation rules
CONTENT_RULES = {
    'max_newlines_consecutive': 3,
    'max_whitespace_consecutive': 10,
    'forbidden_protocols': ['file://', 'ftp://', 'ldap://', 'gopher://'],
    'forbidden_extensions': ['.exe', '.bat', '.cmd', '.scr', '.pif', '.com'],
    'max_url_length': 2048
}

# Backup and recovery settings
BACKUP_SETTINGS = {
    'create_backups': True,
    'max_backup_files': 5,
    'backup_extension': '.backup',
    'backup_timestamp_format': '%Y%m%d_%H%M%S'
}

def get_security_config() -> Dict[str, Any]:
    """
    Get the complete security configuration as a dictionary.
    Useful for validation and auditing.
    """
    return {
        'app_version': APP_VERSION,
        'security_version': SECURITY_VERSION,
        'file_limits': {
            'max_file_size': MAX_FILE_SIZE,
            'max_json_depth': MAX_JSON_DEPTH,
            'max_json_keys': MAX_JSON_KEYS,
            'max_string_length': MAX_STRING_LENGTH
        },
        'token_security': {
            'max_recursion_depth': MAX_RECURSION_DEPTH,
            'max_token_length': MAX_TOKEN_LENGTH,
            'max_total_expansions': MAX_TOTAL_EXPANSIONS
        },
        'web_security': {
            'allowed_schemes': ALLOWED_SCHEMES,
            'blocked_hosts': BLOCKED_HOSTS,
            'max_content_length': MAX_CONTENT_LENGTH,
            'request_timeout': REQUEST_TIMEOUT,
            'max_redirects': MAX_REDIRECTS
        },
        'api_security': {
            'max_retries': MAX_RETRIES,
            'base_delay': BASE_DELAY,
            'max_delay': MAX_DELAY,
            'api_timeout': API_TIMEOUT,
            'max_tokens_per_request': MAX_TOKENS_PER_REQUEST
        },
        'validation_limits': {
            'max_personas': MAX_PERSONAS,
            'max_sections': MAX_SECTIONS,
            'max_steps_per_section': MAX_STEPS_PER_SECTION,
            'valid_step_types': VALID_STEP_TYPES
        }
    }

def validate_environment() -> Dict[str, bool]:
    """
    Validate that the environment is properly configured for security.
    Returns a dictionary with validation results.
    """
    results = {}
    
    # Check required environment variables
    for var in REQUIRED_ENV_VARS:
        results[f"env_{var.lower()}"] = bool(os.getenv(var))
    
    # Check optional environment variables
    for var in OPTIONAL_ENV_VARS:
        results[f"env_{var.lower()}_optional"] = bool(os.getenv(var))
    
    # Check file permissions (if running on Unix-like system)
    if os.name != 'nt':  # Not Windows
        try:
            import stat
            current_dir = os.getcwd()
            dir_stat = os.stat(current_dir)
            # Check if directory is writable by others
            results['dir_permissions_secure'] = not (dir_stat.st_mode & stat.S_IWOTH)
        except Exception:
            results['dir_permissions_secure'] = False
    else:
        results['dir_permissions_secure'] = True  # Skip on Windows
    
    return results

def get_security_summary() -> str:
    """
    Generate a human-readable security configuration summary.
    """
    config = get_security_config()
    env_status = validate_environment()
    
    summary = f"""
🔒 FOCUS GROUP PERSONASV2 - SECURITY CONFIGURATION
================================================================

Application Version: {APP_VERSION}
Security Version: {SECURITY_VERSION}

📁 FILE UPLOAD SECURITY
- Max file size: {MAX_FILE_SIZE // (1024*1024)}MB
- Max JSON depth: {MAX_JSON_DEPTH}
- Max JSON keys: {MAX_JSON_KEYS:,}

🌐 WEB REQUEST SECURITY  
- Allowed schemes: {', '.join(ALLOWED_SCHEMES)}
- Blocked hosts: {len(BLOCKED_HOSTS)} entries
- Max content: {MAX_CONTENT_LENGTH // 1024}KB
- Request timeout: {REQUEST_TIMEOUT}s

🔄 TOKEN RESOLUTION SECURITY
- Max recursion depth: {MAX_RECURSION_DEPTH}
- Max token length: {MAX_TOKEN_LENGTH}
- Max total expansions: {MAX_TOTAL_EXPANSIONS}

🤖 API SECURITY
- Max retries: {MAX_RETRIES}
- Timeout: {API_TIMEOUT}s
- Max tokens per request: {MAX_TOKENS_PER_REQUEST}

👥 PERSONA VALIDATION
- Max personas: {MAX_PERSONAS}
- Max name length: {MAX_PERSONA_NAME_LENGTH}
- Max bio length: {MAX_PERSONA_BIO_LENGTH}

📊 TRANSCRIPT SECURITY
- Max rows: {MAX_TRANSCRIPT_SIZE:,}
- CSV injection protection: Enabled
- Field length limit: {MAX_FIELD_LENGTH}

🔧 ENVIRONMENT STATUS
"""
    
    for key, status in env_status.items():
        status_icon = "✅" if status else "❌"
        summary += f"- {key}: {status_icon}\n"
    
    summary += "\n================================================================"
    
    return summary

# Export security configuration for use in other modules
__all__ = [
    'APP_VERSION', 'SECURITY_VERSION', 
    'MAX_FILE_SIZE', 'MAX_JSON_DEPTH', 'MAX_JSON_KEYS',
    'MAX_RECURSION_DEPTH', 'MAX_TOKEN_LENGTH', 'MAX_TOTAL_EXPANSIONS',
    'ALLOWED_SCHEMES', 'BLOCKED_HOSTS', 'MAX_CONTENT_LENGTH',
    'MAX_RETRIES', 'API_TIMEOUT', 'MAX_PERSONAS',
    'VALID_STEP_TYPES', 'CSV_DANGEROUS_PREFIXES',
    'get_security_config', 'validate_environment', 'get_security_summary'
]
