import 'package:flutter/material.dart';

import '../api.dart';
import '../storage.dart';
import '../theme.dart';

/// Settings tab — server connection (URL + API token, kept in secure
/// storage) and the same server settings the PWA offers: brain
/// provider + key + model, approval mode, browser mode, max steps.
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
  final _keyCtrl = TextEditingController();
  final _modelCtrl = TextEditingController();
  final _maxStepsCtrl = TextEditingController();
  final _memoryKeyCtrl = TextEditingController();
  final _memoryValueCtrl = TextEditingController();
  // No messaging fields (v0.7): WhatsApp/Instagram auto-reply is
  // controlled by talking to Linda in chat; tokens live in .env only.

  /// One entry per brain provider: label, key hint, default model.
  /// "Free" / "Paid" is honest, not a price promise: Gemini, Groq
  /// and OpenRouter have free tiers / free models; Claude and
  /// ChatGPT need paid credits.
  static const _providers = {
    'gemini': (
      label: 'Gemini',
      hint:
          'Free key: aistudio.google.com → Get API key (no card needed). Leave blank to keep the current key.',
      model: 'gemini-2.5-flash',
    ),
    'groq': (
      label: 'Groq',
      hint:
          'Free key: console.groq.com → API Keys (free tier). Leave blank to keep the current key.',
      model: 'llama-3.3-70b-versatile',
    ),
    'openrouter': (
      label: 'OpenRouter',
      hint:
          'Free key: openrouter.ai → Keys. Free models work without credits; paid models need credits. Leave blank to keep the current key.',
      model: 'meta-llama/llama-3.3-70b-instruct:free',
    ),
    'anthropic': (
      label: 'Anthropic Claude',
      hint:
          'Paid: console.anthropic.com → API Keys — Claude needs paid credits. Leave blank to keep the current key.',
      model: 'claude-sonnet-4-5',
    ),
    'openai': (
      label: 'OpenAI ChatGPT',
      hint:
          'Paid: platform.openai.com → API Keys — ChatGPT needs paid credits. Leave blank to keep the current key.',
      model: 'gpt-4o-mini',
    ),
  };

  String _approval = 'auto';
  String _browser = 'visible';
  String _provider = 'gemini';
  bool _keySet = false;
  String _keyMasked = '';
  AppSettings? _settings; // last GET /settings payload
  bool _loading = true;
  bool _saving = false;
  bool _testing = false;
  String? _testMessage;
  bool _testIsError = false;
  String? _message;
  bool _messageIsError = false;
  bool _autoSpeak = false; // voice: read replies aloud (default OFF)
  List<ConnectionStatus> _connections = [];
  bool _connectionsLoading = true;
  List<MemoryFact> _memories = [];
  bool _memoriesLoading = true;
  bool _memoryBusy = false;
  String? _memoryMessage;
  bool _memoryIsError = false;

  /// Bumped on every USER edit in this form (typing, dropdown picks).
  /// Programmatic .text sets never fire onChanged, so they never bump
  /// it. A load or save that resolves after the user edited meanwhile
  /// must not rewrite the fields — see _load() and _save().
  int _editGen = 0;

  void _markEdited() {
    _editGen++;
  }

  @override
  void initState() {
    super.initState();
    _urlCtrl.text = widget.config.baseUrl;
    _tokenCtrl.text = widget.config.apiToken;
    _load();
    _loadConnections();
    _loadMemories();
    _loadVoicePrefs();
  }

  Future<void> _loadMemories() async {
    try {
      final list = await widget.api.getMemories();
      if (!mounted) return;
      setState(() {
        _memories = list;
        _memoriesLoading = false;
      });
    } catch (_) {
      if (!mounted) return;
      setState(() => _memoriesLoading = false);
    }
  }

  Future<void> _addMemory() async {
    final key = _memoryKeyCtrl.text.trim();
    final value = _memoryValueCtrl.text.trim();
    if (key.isEmpty || value.isEmpty) {
      setState(() {
        _memoryMessage = 'Give the fact a name and the fact itself.';
        _memoryIsError = true;
      });
      return;
    }
    setState(() => _memoryBusy = true);
    try {
      final list = await widget.api.addMemory(key, value);
      if (!mounted) return;
      setState(() {
        _memories = list;
        _memoryBusy = false;
        _memoryMessage = 'Saved — Linda will remember it in every chat.';
        _memoryIsError = false;
      });
      _memoryKeyCtrl.clear();
      _memoryValueCtrl.clear();
    } catch (e) {
      if (!mounted) return;
      setState(() {
        _memoryBusy = false;
        _memoryMessage = e.toString();
        _memoryIsError = true;
      });
    }
  }

  Future<void> _deleteMemory(String key) async {
    setState(() => _memoryBusy = true);
    try {
      final list = await widget.api.deleteMemory(key);
      if (!mounted) return;
      setState(() {
        _memories = list;
        _memoryBusy = false;
        _memoryMessage = 'Forgotten: $key.';
        _memoryIsError = false;
      });
    } catch (e) {
      if (!mounted) return;
      setState(() {
        _memoryBusy = false;
        _memoryMessage = e.toString();
        _memoryIsError = true;
      });
    }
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
    _keyCtrl.dispose();
    _modelCtrl.dispose();
    _maxStepsCtrl.dispose();
    _memoryKeyCtrl.dispose();
    _memoryValueCtrl.dispose();
    super.dispose();
  }

  /// Key prefixes that identify a provider reliably — only used to
  /// pre-fill the dropdown when a key is pasted. A bare "sk-..." key
  /// is ambiguous (OpenAI and Groq both use it) and never auto-picks.
  static String? _detectProviderHint(String key) {
    const hints = {
      'AIza': 'gemini',
      'gsk_': 'groq',
      'sk-or-': 'openrouter',
      'sk-ant-': 'anthropic',
      'sk-proj-': 'openai',
    };
    for (final e in hints.entries) {
      if (key.startsWith(e.key)) return e.value;
    }
    return null;
  }

  /// Show one provider's saved key/model state in the fields.
  /// [keepKey] is true when the switch was triggered by pasting a
  /// key whose prefix names another provider: the pasted text must
  /// survive the switch (clearing it here used to wipe the key the
  /// user had just pasted, so it had to be pasted a second time).
  void _showProvider(String provider, {bool keepKey = false}) {
    final s = _settings;
    final meta = _providers[provider] ?? _providers['gemini']!;
    _markEdited();
    setState(() {
      _provider = provider;
      if (!keepKey) _keyCtrl.clear();
      _keySet = s?.providerKeySet[provider] ?? false;
      _keyMasked = s?.providerKeyMasked[provider] ?? '';
      final savedModel = s?.providerModels[provider] ?? '';
      _modelCtrl.text = savedModel.isNotEmpty ? savedModel : meta.model;
      _testMessage = null;
    });
  }

  Future<void> _load() async {
    final genAtLoad = _editGen;
    try {
      final s = await widget.api.getSettings();
      if (!mounted) return;
      setState(() {
        _settings = s;
        if (_editGen == genAtLoad) {
          // Nothing typed/picked while the load was in flight: fill
          // the form from the server. Otherwise the fields keep the
          // user's newer edits — a slow load used to wipe them with
          // the saved values.
          _provider =
              _providers.containsKey(s.provider) ? s.provider : 'gemini';
          _keySet = s.keySet;
          _keyMasked = s.keyMasked;
          _modelCtrl.text = s.model;
          _approval = s.approvalMode;
          _browser = s.browserHeadless ? 'headless' : 'visible';
          _maxStepsCtrl.text = s.maxAgentSteps.toString();
        } else {
          // Only the key hint refreshes — it is display-only and
          // belongs to whichever provider is selected now.
          _keySet = s.providerKeySet[_provider] ?? false;
          _keyMasked = s.providerKeyMasked[_provider] ?? '';
        }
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

  /// "Test key": one tiny call with the SAVED key of the selected
  /// provider. A rejected key is a test result, shown inline.
  Future<void> _testKey() async {
    final provider = _provider;
    setState(() {
      _testing = true;
      _testMessage = null;
    });
    try {
      final (ok, message) = await widget.api.testProvider(provider);
      if (!mounted) return;
      if (_provider != provider) {
        // The user switched provider while the test ran — a Gemini
        // result shown under the Groq fields is a stale answer.
        // Drop it (but stop the spinner either way).
        setState(() => _testing = false);
        return;
      }
      setState(() {
        _testing = false;
        _testMessage = message;
        _testIsError = !ok;
      });
    } catch (e) {
      if (!mounted) return;
      if (_provider != provider) {
        setState(() => _testing = false);
        return;
      }
      setState(() {
        _testing = false;
        _testMessage = e.toString();
        _testIsError = true;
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

    // The rest goes to the server (same as the PWA). The key/model
    // fields always belong to the selected provider.
    final payload = <String, dynamic>{
      'provider': _provider,
      'approval_mode': _approval,
      'browser_headless': _browser == 'headless',
      'max_agent_steps': maxSteps,
      '${_provider}_model': _modelCtrl.text.trim(),
    };
    if (_keyCtrl.text.trim().isNotEmpty) {
      payload['${_provider}_api_key'] = _keyCtrl.text.trim();
    }
    // Edits made while the save is in flight survive it: the reload
    // after Save used to wipe the model field and clear a just-typed
    // key with the saved values.
    final genAtSave = _editGen;
    try {
      await widget.api.updateSettings(payload);
      if (!mounted) return;
      final editedDuringSave = _editGen != genAtSave;
      setState(() {
        _saving = false;
        _message = 'Settings saved — applied without a restart.';
        _messageIsError = false;
        if (!editedDuringSave) _keyCtrl.clear();
      });
      if (!editedDuringSave) await _load();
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
              child: Text(c.status == 'connected' ? 'Manage' : 'Connect'),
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
      body =
          'One-time setup: in the project folder (venv active) run:\n\n'
          'python -m backend.app.gmail.auth\n\n'
          "Google's consent screen opens — click Allow once. "
          'Full steps are in GMAIL_SETUP.md.';
    } else {
      final String platform = c.id == 'whatsapp' ? 'WhatsApp' : 'Instagram';
      body =
          "In chat, tell Linda: 'watch my $platform messages' — "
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
          style: TextStyle(color: LindaTheme.mutedFor(context), fontSize: 13),
        ),
        _section('Appearance'),
        SwitchListTile(
          title: const Text(
            'Dark mode',
            style: TextStyle(fontSize: 14, fontWeight: FontWeight.w600),
          ),
          subtitle: Text(
            'Dark background for night use. Saved on this phone only, applies right away.',
            style: TextStyle(color: LindaTheme.mutedFor(context), fontSize: 12),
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
            DropdownMenuItem(value: 'medium', child: Text('Medium (default)')),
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
          style: TextStyle(color: LindaTheme.mutedFor(context), fontSize: 12),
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
          onChanged: (_) => _markEdited(),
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
          onChanged: (_) => _markEdited(),
          decoration: const InputDecoration(
            hintText: 'Not needed for a laptop server',
          ),
        ),
        _section('Brain'),
        _fieldLabel(
          'Brain provider',
          'Pick whose key you paste below. Gemini, Groq and OpenRouter have free tiers; Claude and ChatGPT need paid credits.',
        ),
        DropdownButtonFormField<String>(
          initialValue: _provider,
          decoration: const InputDecoration(),
          items: const [
            DropdownMenuItem(
              value: 'gemini',
              child: Text('Gemini — free (default)'),
            ),
            DropdownMenuItem(value: 'groq', child: Text('Groq — free')),
            DropdownMenuItem(
              value: 'openrouter',
              child: Text('OpenRouter — free models'),
            ),
            DropdownMenuItem(
              value: 'anthropic',
              child: Text('Anthropic Claude — paid, needs credits'),
            ),
            DropdownMenuItem(
              value: 'openai',
              child: Text('OpenAI ChatGPT — paid, needs credits'),
            ),
          ],
          onChanged: (v) {
            if (v != null && v != _provider) _showProvider(v);
          },
        ),
        _fieldLabel(
          '${_providers[_provider]?.label ?? 'Gemini'} API key',
          _providers[_provider]?.hint,
        ),
        TextField(
          key: const Key('providerApiKeyField'),
          controller: _keyCtrl,
          obscureText: true,
          autocorrect: false,
          onChanged: (v) {
            _markEdited();
            // Pasting a key pre-fills the provider from its prefix
            // (a bare "sk-..." key is ambiguous and never auto-picks).
            // Keep the pasted text: switching providers must not
            // wipe the key that triggered the switch.
            final hint = _detectProviderHint(v.trim());
            if (hint != null && hint != _provider) {
              _showProvider(hint, keepKey: true);
            }
          },
          decoration: InputDecoration(
            hintText: _keySet ? 'Key set: $_keyMasked' : 'No key set yet',
          ),
        ),
        const SizedBox(height: 10),
        Align(
          alignment: Alignment.centerLeft,
          child: OutlinedButton(
            onPressed: _testing ? null : _testKey,
            child: Text(_testing ? 'Testing…' : 'Test key'),
          ),
        ),
        if (_testMessage != null)
          Padding(
            padding: const EdgeInsets.only(top: 6),
            child: Text(
              _testMessage!,
              style: TextStyle(
                color: _testIsError ? LindaTheme.danger : LindaTheme.green,
                fontSize: 12,
              ),
            ),
          ),
        Text(
          'Checks the saved key with one tiny call to the provider. Just pasted a new key? Tap Save settings first, then Test key.',
          style: TextStyle(color: LindaTheme.mutedFor(context), fontSize: 12),
        ),
        _fieldLabel('${_providers[_provider]?.label ?? 'Gemini'} model name'),
        TextField(
          key: const Key('providerModelField'),
          controller: _modelCtrl,
          autocorrect: false,
          onChanged: (_) => _markEdited(),
        ),
        _section('Connections'),
        Text(
          'WhatsApp and Instagram auto-reply, and Gmail reading — what is connected right now. Tokens are never shown here.',
          style: TextStyle(color: LindaTheme.mutedFor(context), fontSize: 13),
        ),
        const SizedBox(height: 10),
        if (_connectionsLoading)
          const Center(child: CircularProgressIndicator())
        else if (_connections.isEmpty)
          Text(
            "Couldn't load connections — is the server running?",
            style: TextStyle(color: LindaTheme.mutedFor(context), fontSize: 13),
          )
        else
          ..._connections.map(_connectionRow),
        _section('What Linda remembers about you'),
        Text(
          'Facts Linda saved about you — she uses them in every chat. Add or delete them here anytime. Nothing is saved without you telling her.',
          style: TextStyle(color: LindaTheme.mutedFor(context), fontSize: 13),
        ),
        const SizedBox(height: 10),
        if (_memoriesLoading)
          const Center(child: CircularProgressIndicator())
        else if (_memories.isEmpty)
          Text(
            'Nothing saved yet — tell Linda "mera naam … hai, yaad rakh lo" in chat, or add a fact below.',
            style: TextStyle(color: LindaTheme.mutedFor(context), fontSize: 13),
          )
        else
          ..._memories.map(
            (fact) => Padding(
              padding: const EdgeInsets.only(bottom: 8),
              child: Row(
                children: [
                  Expanded(
                    child: RichText(
                      text: TextSpan(
                        style: TextStyle(
                          color: LindaTheme.textFor(context),
                          fontSize: 13.5,
                        ),
                        children: [
                          TextSpan(
                            text: fact.key,
                            style: const TextStyle(fontWeight: FontWeight.w700),
                          ),
                          TextSpan(text: ': ${fact.value}'),
                        ],
                      ),
                    ),
                  ),
                  TextButton(
                    onPressed: _memoryBusy
                        ? null
                        : () => _deleteMemory(fact.key),
                    child: const Text('Delete'),
                  ),
                ],
              ),
            ),
          ),
        _fieldLabel('Add a fact'),
        TextField(
          controller: _memoryKeyCtrl,
          autocorrect: false,
          decoration: const InputDecoration(hintText: 'Key (e.g. name)'),
        ),
        const SizedBox(height: 8),
        TextField(
          controller: _memoryValueCtrl,
          autocorrect: false,
          decoration: const InputDecoration(hintText: 'Fact (e.g. Alex)'),
        ),
        const SizedBox(height: 10),
        Align(
          alignment: Alignment.centerLeft,
          child: OutlinedButton(
            onPressed: _memoryBusy ? null : _addMemory,
            child: const Text('Remember'),
          ),
        ),
        if (_memoryMessage != null)
          Padding(
            padding: const EdgeInsets.only(top: 6),
            child: Text(
              _memoryMessage!,
              style: TextStyle(
                color: _memoryIsError ? LindaTheme.danger : LindaTheme.green,
                fontSize: 12,
              ),
            ),
          ),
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
          onChanged: (v) => setState(() {
            _markEdited();
            _approval = v ?? 'auto';
          }),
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
          onChanged: (v) => setState(() {
            _markEdited();
            _browser = v ?? 'visible';
          }),
        ),
        _fieldLabel(
          'Max steps per task (1–50)',
          'The most steps the agent can take in one task.',
        ),
        TextField(
          controller: _maxStepsCtrl,
          keyboardType: TextInputType.number,
          onChanged: (_) => _markEdited(),
        ),
        _section('Voice — hear the replies?'),
        SwitchListTile(
          title: const Text(
            'Auto-speak replies',
            style: TextStyle(fontSize: 14, fontWeight: FontWeight.w600),
          ),
          subtitle: Text(
            'Reads every agent reply aloud automatically. Even with it off, you can still listen anytime with the speaker button on any agent message. This setting is saved on this phone only.',
            style: TextStyle(color: LindaTheme.mutedFor(context), fontSize: 12),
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
