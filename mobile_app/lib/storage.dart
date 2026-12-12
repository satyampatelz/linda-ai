import 'package:flutter_secure_storage/flutter_secure_storage.dart';

/// Server connection details, kept in the phone's secure storage
/// (Android Keystore). Never leaves the device except as the
/// Authorization header to the user's own server.
class ServerConfig {
  ServerConfig({required String baseUrl, required this.apiToken})
    : baseUrl = normalizeBaseUrl(baseUrl);

  /// Forgive how people actually type a server address: surrounding
  /// spaces, a trailing slash, or no scheme at all ("192.168.1.5:8000"
  /// for the laptop on Wi-Fi) all become a usable absolute URL.
  /// Without this, a scheme-less address made every request fail
  /// with "can't reach the server" even though the server was up.
  static String normalizeBaseUrl(String url) {
    var u = url.trim();
    while (u.endsWith('/')) {
      u = u.substring(0, u.length - 1);
    }
    if (u.isEmpty) return defaultBaseUrl;
    if (!u.startsWith('http://') && !u.startsWith('https://')) {
      u = 'http://$u';
    }
    return u;
  }

  static const String defaultBaseUrl = 'http://127.0.0.1:8000';

  static const _storage = FlutterSecureStorage();
  static const _urlKey = 'server_url';
  static const _tokenKey = 'api_token';

  final String baseUrl;
  final String apiToken;

  ServerConfig copyWith({String? baseUrl, String? apiToken}) {
    return ServerConfig(
      baseUrl: baseUrl ?? this.baseUrl,
      apiToken: apiToken ?? this.apiToken,
    );
  }

  static Future<ServerConfig> load() async {
    try {
      final url = await _storage.read(key: _urlKey);
      final token = await _storage.read(key: _tokenKey);
      return ServerConfig(
        baseUrl: (url == null || url.isEmpty) ? defaultBaseUrl : url,
        apiToken: token ?? '',
      );
    } catch (_) {
      // Secure storage unavailable (keystore hiccup): fall back to
      // the defaults instead of leaving the app on the splash screen
      // forever — Settings can still fix the address.
      return ServerConfig(baseUrl: defaultBaseUrl, apiToken: '');
    }
  }

  Future<void> save() async {
    await _storage.write(key: _urlKey, value: baseUrl);
    await _storage.write(key: _tokenKey, value: apiToken);
  }
}

/// Voice preferences, kept on this phone only (same secure storage).
/// Auto-speak is OFF by default — the user turns it on in Settings.
class VoicePrefs {
  VoicePrefs._();

  static const _storage = FlutterSecureStorage();
  static const _autoSpeakKey = 'auto_speak';

  static Future<bool> loadAutoSpeak() async {
    try {
      return (await _storage.read(key: _autoSpeakKey)) == '1';
    } catch (_) {
      return false;
    }
  }

  static Future<void> saveAutoSpeak(bool value) async {
    try {
      await _storage.write(key: _autoSpeakKey, value: value ? '1' : '0');
    } catch (_) {}
  }
}

/// Appearance preference (dark mode), kept on this phone only.
/// Light is the default — dark is opt-in from Settings.
class ThemePrefs {
  ThemePrefs._();

  static const _storage = FlutterSecureStorage();
  static const _darkModeKey = 'dark_mode';

  static Future<bool> loadDarkMode() async {
    try {
      return (await _storage.read(key: _darkModeKey)) == '1';
    } catch (_) {
      return false;
    }
  }

  static Future<void> saveDarkMode(bool value) async {
    try {
      await _storage.write(key: _darkModeKey, value: value ? '1' : '0');
    } catch (_) {}
  }
}

/// Chat text size (small / medium / large), kept on this phone only.
/// Medium is the default — the PWA uses the same three sizes.
class FontSizePrefs {
  FontSizePrefs._();

  static const _storage = FlutterSecureStorage();
  static const _fontSizeKey = 'font_size';

  static Future<String> loadFontSize() async {
    try {
      final v = await _storage.read(key: _fontSizeKey);
      return (v == 'small' || v == 'large') ? v! : 'medium';
    } catch (_) {
      return 'medium';
    }
  }

  static Future<void> saveFontSize(String size) async {
    try {
      await _storage.write(key: _fontSizeKey, value: size);
    } catch (_) {}
  }
}

/// Welcome tour — shown once on first run (and again from
/// Settings → Help). Kept on this phone only.
class TourPrefs {
  TourPrefs._();

  static const _storage = FlutterSecureStorage();
  static const _tourDoneKey = 'tour_done';

  static Future<bool> loadTourDone() async {
    try {
      return (await _storage.read(key: _tourDoneKey)) == '1';
    } catch (_) {
      return false;
    }
  }

  static Future<void> saveTourDone() async {
    try {
      await _storage.write(key: _tourDoneKey, value: '1');
    } catch (_) {}
  }
}

/// Saved as the user types (debounced), restored when the chat is
/// reopened, cleared when the message is sent.
class DraftPrefs {
  DraftPrefs._();

  static const _storage = FlutterSecureStorage();

  static String _key(int? conversationId) => 'draft_${conversationId ?? 'new'}';

  static Future<String?> loadDraft(int? conversationId) async {
    try {
      final text = await _storage.read(key: _key(conversationId));
      return (text == null || text.isEmpty) ? null : text;
    } catch (_) {
      return null;
    }
  }

  static Future<void> saveDraft(int? conversationId, String text) async {
    try {
      if (text.isEmpty) {
        await _storage.delete(key: _key(conversationId));
      } else {
        await _storage.write(key: _key(conversationId), value: text);
      }
    } catch (_) {}
  }

  static Future<void> clearDraft(int? conversationId) async {
    try {
      await _storage.delete(key: _key(conversationId));
    } catch (_) {}
  }
}
