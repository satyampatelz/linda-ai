import 'package:flutter/material.dart';

import '../api.dart';
import '../storage.dart';
import '../theme.dart';

/// Settings tab — server connection (URL + API token, kept in secure
/// storage) and the same server settings the PWA offers: Gemini key
/// and model, approval mode, browser mode, max steps.
///
/// There is deliberately NO language option: the agent auto-adapts its
/// reply language to whatever the user chats in (English default).
class SettingsScreen extends StatefulWidget {
  const SettingsScreen({
    required this.api,
    required this.config,
    required this.darkMode,
    required this.onThemeChanged,
    required this.fontSize,
    required this.onFontSizeChanged,
    this.onShowTour,
    required this.onConfigChanged,
    this.onOpenChat,
    super.key,
  });

  final ApiClient api;
  final ServerConfig config;
  final bool darkMode;
  final void Function(bool darkMode) onThemeChanged;

  /// Chat text size (small / medium / large) — phone-only preference.
  final String fontSize;
  final void Function(String fontSize) onFontSizeChanged;

  /// Reopen the welcome tour (HomeScreen shows the dialog).
  final void Function()? onShowTour;
  final void Function(ServerConfig config) onConfigChanged;
  final void Function()? onOpenChat; // switch to the Chat tab (Connect flow)

  @override
  State<SettingsScreen> createState() => _SettingsScreenState();
}

class _SettingsScreenState extends State<SettingsScreen> {
  final _urlCtrl = TextEditingController();
  final _tokenCtrl = TextEditingController();
  final _geminiKeyCtrl = TextEditingController();
  final _geminiModelCtrl = TextEditingController();
  final _maxStepsCtrl = TextEditingController();
  // No messaging fields (v0.7): WhatsApp/Instagram auto-reply is
  // controlled by talking to Linda in chat; tokens live in .env only.

  String _approval = 'auto';
  String _browser = 'visible';
  bool _geminiKeySet = false;
  String _geminiKeyMasked = '';
  bool _loading = true;
  bool _saving = false;
  String? _message;
  bool _messageIsError = false;
  bool _autoSpeak = false; // voice: read replies aloud (default OFF)
  List<ConnectionStatus> _connections = [];
  bool _connectionsLoading = true;

  @override
  void initState() {
    super.initState();
    _urlCtrl.text = widget.config.baseUrl;
    _tokenCtrl.text = widget.config.apiToken;
    _load();
    _loadConnections();
    _loadVoicePrefs();
  }

  Future<void> _loadConnections() async {
    try {
      final list = await widget.api.getConnections();
      if (!mounted) return;
      setState(() {
        _connections = list;
        _connectionsLoading = false;
      });
    } catch (_) {
      if (!mounted) return;
      setState(() => _connectionsLoading = false);
    }
  }

  Future<void> _loadVoicePrefs() async {
    final autoSpeak = await VoicePrefs.loadAutoSpeak();
    if (!mounted) return;
    setState(() => _autoSpeak = autoSpeak);
  }

  Future<void> _setAutoSpeak(bool value) async {
    setState(() => _autoSpeak = value);
    await VoicePrefs.saveAutoSpeak(value);
  }

  @override
  void dispose() {
    _urlCtrl.dispose();
    _tokenCtrl.dispose();
    _geminiKeyCtrl.dispose();
    _geminiModelCtrl.dispose();
    _maxStepsCtrl.dispose();
    super.dispose();
  }

  Future<void> _load() async {
    try {
      final s = await widget.api.getSettings();
      if (!mounted) return;
      setState(() {
        _geminiModelCtrl.text = s.geminiModel;
        _geminiKeySet = s.geminiKeySet;
        _geminiKeyMasked = s.geminiKeyMasked;
        _approval = s.approvalMode;
        _browser = s.browserHeadless ? 'headless' : 'visible';
        _maxStepsCtrl.text = s.maxAgentSteps.toString();
        _loading = false;
      });
    } catch (e) {
      if (!mounted) return;
      setState(() {
        _loading = false;
        _message = e.toString();
        _messageIsError = true;
      });
    }
  }

  Future<void> _save() async {
    final url = _urlCtrl.text.trim();
    if (url.isEmpty) {
      setState(() {
        _message = 'Server URL cannot be empty.';
        _messageIsError = true;
      });
      return;
    }
    final maxSteps = int.tryParse(_maxStepsCtrl.text.trim());
    if (maxSteps == null || maxSteps < 1 || maxSteps > 50) {
      setState(() {
        _message = 'Max steps must be between 1 and 50.';
        _messageIsError = true;
      });
      return;
    }
    setState(() {
      _saving = true;
      _message = null;
    });

    // Server connection lives in secure storage on this phone only.
    final config = ServerConfig(baseUrl: url, apiToken: _tokenCtrl.text.trim());
    await config.save();
    widget.api.updateConfig(config);
    widget.onConfigChanged(config);

    // The rest goes to the server (same as the PWA).
    final payload = <String, dynamic>{
      'gemini_model': _geminiModelCtrl.text.trim(),
      'approval_mode': _approval,
      'browser_headless': _browser == 'headless',
      'max_agent_steps': maxSteps,
    };
    if (_geminiKeyCtrl.text.trim().isNotEmpty) {
      payload['gemini_api_key'] = _geminiKeyCtrl.text.trim();
    }
    try {
      await widget.api.updateSettings(payload);
      if (!mounted) return;
      setState(() {
        _saving = false;
        _message = 'Settings saved — applied without a restart.';
        _messageIsError = false;
        _geminiKeyCtrl.clear();
      });
      await _load();
    } catch (e) {
      if (!mounted) return;
      setState(() {
        _saving = false;
        _message = e.toString();
        _messageIsError = true;
      });
    }
  }

  Widget _section(String title) {
    return Padding(
      padding: const EdgeInsets.only(top: 18, bottom: 8),
      child: Text(
        title,
        style: const TextStyle(fontSize: 16, fontWeight: FontWeight.w700),
      ),
    );
  }

  Widget _fieldLabel(String label, [String? hint]) {
    return Padding(
      padding: const EdgeInsets.only(bottom: 5, top: 12),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Text(
            label,
            style: const TextStyle(fontSize: 13, fontWeight: FontWeight.w600),
          ),
          if (hint != null) ...[
            const SizedBox(height: 2),
            Text(
              hint,
              style: TextStyle(
                color: LindaTheme.mutedFor(context),
                fontSize: 12,
              ),
            ),
          ],
        ],
      ),
    );
  }

  /// One Connections row: name + status pill + detail + Connect/Manage.
  /// WhatsApp/Instagram connect through the chat secure box (tell Linda
  /// to watch the platform's messages); Gmail needs the one-time
  /// terminal auth — both are shown in a dialog, nothing is faked.
  Widget _connectionRow(ConnectionStatus c) {
    final Color pillBg;
    final Color pillFg;
    final String pillLabel;
    switch (c.status) {
      case 'connected':
        pillBg = const Color(0xFFDCFCE7);
        pillFg = LindaTheme.green;
        pillLabel = 'Connected';
      case 'incomplete':
        pillBg = const Color(0xFFFEF3C7);
        pillFg = LindaTheme.amber;
        pillLabel = 'Setup incomplete';
      default:
        pillBg = const Color(0xFFF1F5F9);
        pillFg = LindaTheme.mutedFor(context);
        pillLabel = 'Not connected';
    }
    return Container(
      margin: const EdgeInsets.only(bottom: 10),
      padding: const EdgeInsets.all(12),
      decoration: BoxDecoration(
        color: LindaTheme.glassStrongFor(context),
        borderRadius: BorderRadius.circular(16),
        border: Border.all(color: LindaTheme.borderFor(context)),
        boxShadow: const [
          BoxShadow(
            color: Color(0x145A6EA0),
            blurRadius: 2,
            offset: Offset(0, 1),
          ),
          BoxShadow(
            color: Color(0x1F5A6EA0),
            blurRadius: 14,
            offset: Offset(0, 4),
          ),
        ],
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Row(
            mainAxisAlignment: MainAxisAlignment.spaceBetween,
            children: [
              Text(
                c.name,
                style: const TextStyle(
                  fontSize: 14,
                  fontWeight: FontWeight.w700,
                ),
              ),
              Container(
                padding: const EdgeInsets.symmetric(
                  horizontal: 10,
                  vertical: 4,
                ),
                decoration: BoxDecoration(
                  color: pillBg,
                  borderRadius: BorderRadius.circular(999),
                ),
                child: Text(
                  pillLabel,
                  style: TextStyle(
                    fontSize: 11,
                    fontWeight: FontWeight.w600,
                    color: pillFg,
                  ),
                ),
              ),
            ],
          ),
          if (c.detail.isNotEmpty)
            Padding(
              padding: const EdgeInsets.only(top: 5),
              child: Text(
                c.detail,
                style: TextStyle(
                  color: LindaTheme.mutedFor(context),
                  fontSize: 12,
                ),
              ),
            ),
          const SizedBox(height: 9),
          Align(
            alignment: Alignment.centerLeft,
            child: OutlinedButton(
              onPressed: () => _showConnectDialog(c),
              child: Text(
                c.status == 'connected' ? 'Manage' : 'Connect',
              ),
            ),
          ),
        ],
      ),
    );
  }

  void _showConnectDialog(ConnectionStatus c) {
    final String body;
    final List<Widget> actions = [
      TextButton(
        onPressed: () => Navigator.pop(context),
        child: const Text('Close'),
      ),
    ];
    if (c.id == 'gmail') {
      body = 'One-time setup: in the project folder (venv active) run:\n\n'
          'python -m backend.app.gmail.auth\n\n'
          "Google's consent screen opens — click Allow once. "
          'Full steps are in GMAIL_SETUP.md.';
    } else {
      final String platform = c.id == 'whatsapp' ? 'WhatsApp' : 'Instagram';
      body = "In chat, tell Linda: 'watch my $platform messages' — "
          "she'll open the secure box for the token. Auto-reply "
          'starts as soon as you save it.';
      actions.insert(
        0,
        TextButton(
          onPressed: () {
            Navigator.pop(context);
            widget.onOpenChat?.call();
          },
          child: const Text('Go to chat'),
        ),
      );
    }
    showDialog<void>(
      context: context,
      builder: (context) => AlertDialog(
        title: Text('Connect ${c.name}'),
        content: Text(body),
        actions: actions,
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    if (_loading) {
      return const Center(child: CircularProgressIndicator());
    }
    return ListView(
      padding: const EdgeInsets.fromLTRB(16, 8, 16, 24),
      children: [
        Text(
          'Change everything here — no need to edit any file. '
          'Applies as soon as you save, no restart needed.',
          style: TextStyle(
            color: LindaTheme.mutedFor(context),
            fontSize: 13,
          ),
        ),
        _section('Appearance'),
        SwitchListTile(
          title: const Text(
            'Dark mode',
            style: TextStyle(fontSize: 14, fontWeight: FontWeight.w600),
          ),
          subtitle: Text(
            'Dark background for night use. Saved on this phone only, applies right away.',
            style: TextStyle(
              color: LindaTheme.mutedFor(context),
              fontSize: 12,
            ),
          ),
          value: widget.darkMode,
          activeThumbColor: LindaTheme.accent,
          onChanged: widget.onThemeChanged,
          contentPadding: EdgeInsets.zero,
        ),
        _fieldLabel(
          'Text size',
          'Chat text size for the whole app. Saved on this phone only.',
        ),
        DropdownButtonFormField<String>(
          initialValue: widget.fontSize,
          decoration: const InputDecoration(),
          items: const [
            DropdownMenuItem(value: 'small', child: Text('Small')),
            DropdownMenuItem(
              value: 'medium',
              child: Text('Medium (default)'),
            ),
            DropdownMenuItem(value: 'large', child: Text('Large')),
          ],
          onChanged: (v) {
            if (v != null) widget.onFontSizeChanged(v);
          },
        ),
        _section('Help'),
        Align(
          alignment: Alignment.centerLeft,
          child: OutlinedButton(
            onPressed: widget.onShowTour,
            child: const Text('Take the tour'),
          ),
        ),
        Text(
          'A quick walk through the chat, the browser panel, connections and settings.',
          style: TextStyle(
            color: LindaTheme.mutedFor(context),
            fontSize: 12,
          ),
        ),
        _section('Server connection'),
        _fieldLabel(
          'Server URL',
          'For your laptop: http://127.0.0.1:8000 (or the laptop IP on the same Wi-Fi). For cloud: https://your-domain',
        ),
        TextField(
          controller: _urlCtrl,
          keyboardType: TextInputType.url,
          autocorrect: false,
          decoration: const InputDecoration(hintText: 'http://127.0.0.1:8000'),
        ),
        _fieldLabel(
          'API token (cloud server only)',
          'This token is saved on this phone only. Enter the API_TOKEN from the cloud server .env file.',
        ),
        TextField(
          controller: _tokenCtrl,
          obscureText: true,
          autocorrect: false,
          decoration: const InputDecoration(
            hintText: 'Not needed for a laptop server',
          ),
        ),
        _section('Brain — Google Gemini (free tier)'),
        _fieldLabel(
          'Gemini API key',
          'Free key: aistudio.google.com → Get API key (no card needed). Leave blank to keep the current key.',
        ),
        TextField(
          controller: _geminiKeyCtrl,
          obscureText: true,
          autocorrect: false,
          decoration: InputDecoration(
            hintText: _geminiKeySet
                ? 'Key set: $_geminiKeyMasked'
                : 'No key set yet',
          ),
        ),
        _fieldLabel('Gemini model name'),
        TextField(controller: _geminiModelCtrl, autocorrect: false),
        _section('Connections'),
        Text(
          'WhatsApp and Instagram auto-reply, and Gmail reading — what is connected right now. Tokens are never shown here.',
          style: TextStyle(
            color: LindaTheme.mutedFor(context),
            fontSize: 13,
          ),
        ),
        const SizedBox(height: 10),
        if (_connectionsLoading)
          const Center(child: CircularProgressIndicator())
        else if (_connections.isEmpty)
          Text(
            "Couldn't load connections — is the server running?",
            style: TextStyle(
              color: LindaTheme.mutedFor(context),
              fontSize: 13,
            ),
          )
        else
          ..._connections.map(_connectionRow),
        _section('How the agent works'),
        _fieldLabel('Approval mode'),
        DropdownButtonFormField<String>(
          initialValue: _approval,
          decoration: const InputDecoration(),
          items: const [
            DropdownMenuItem(
              value: 'auto',
              child: Text('Auto — does what you ask right away (default)'),
            ),
            DropdownMenuItem(
              value: 'ask',
              child: Text('Ask — asks before push/submit'),
            ),
          ],
          onChanged: (v) => setState(() => _approval = v ?? 'auto'),
        ),
        _fieldLabel('Browser'),
        DropdownButtonFormField<String>(
          initialValue: _browser,
          decoration: const InputDecoration(),
          items: const [
            DropdownMenuItem(
              value: 'visible',
              child: Text('Visible — you watch Chrome on screen'),
            ),
            DropdownMenuItem(
              value: 'headless',
              child: Text('Headless — runs in the background'),
            ),
          ],
          onChanged: (v) => setState(() => _browser = v ?? 'visible'),
        ),
        _fieldLabel(
          'Max steps per task (1–50)',
          'The most steps the agent can take in one task.',
        ),
        TextField(
          controller: _maxStepsCtrl,
          keyboardType: TextInputType.number,
        ),
        _section('Voice — hear the replies?'),
        SwitchListTile(
          title: const Text(
            'Auto-speak replies',
            style: TextStyle(fontSize: 14, fontWeight: FontWeight.w600),
          ),
          subtitle: Text(
            'Reads every agent reply aloud automatically. Even with it off, you can still listen anytime with the speaker button on any agent message. This setting is saved on this phone only.',
            style: TextStyle(
              color: LindaTheme.mutedFor(context),
              fontSize: 12,
            ),
          ),
          value: _autoSpeak,
          activeThumbColor: LindaTheme.accent,
          onChanged: _setAutoSpeak,
          contentPadding: EdgeInsets.zero,
        ),
        const SizedBox(height: 20),
        if (_message != null)
          Container(
            padding: const EdgeInsets.all(12),
            margin: const EdgeInsets.only(bottom: 12),
            decoration: BoxDecoration(
              color: _messageIsError
                  ? const Color(0xFFFEE2E2)
                  : const Color(0xFFDCFCE7),
              borderRadius: BorderRadius.circular(10),
              border: Border.all(
                color: _messageIsError
                    ? const Color(0xFFFCA5A5)
                    : const Color(0xFF86EFAC),
              ),
            ),
            child: Text(_message!),
          ),
        FilledButton(
          onPressed: _saving ? null : _save,
          child: Text(_saving ? 'Saving…' : 'Save settings'),
        ),
      ],
    );
  }
}
