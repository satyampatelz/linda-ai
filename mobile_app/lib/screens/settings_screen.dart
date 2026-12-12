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
    this.active = true,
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

  /// True while this tab is visible. Becoming visible reloads
  /// settings/connections/memory (they change from chat too — a
  /// connection finished in the secure box, a fact Linda saved);
  /// leaving the tab re-masks a revealed key.
  final bool active;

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
  // Saved-key View/Hide: the revealed key lives ONLY in this
  // state after the user's explicit View tap — never stored,
  // never logged, cleared on Hide / provider switch / save.
  String? _revealedKey;
  bool _viewingKey = false;
  bool _removingKey = false;
  String? _viewKeyError;
  bool _autoSpeak = false; // voice: read replies aloud (default OFF)
  List<ConnectionStatus> _connections = [];
  bool _connectionsLoading = true;
  bool _connectionsFailed = false;
  int _connectionsGen = 0;
  List<MemoryFact> _memories = [];
  bool _memoriesLoading = true;
  bool _memoriesFailed = false;
  int _memoriesGen = 0;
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

  @override
  void didUpdateWidget(SettingsScreen oldWidget) {
    super.didUpdateWidget(oldWidget);
    // After Save, the parent hands back the normalized config —
    // show the address as it was actually saved (scheme added,
    // trailing slash dropped) instead of the raw typed text.
    if (widget.config.baseUrl != oldWidget.config.baseUrl &&
        ServerConfig.normalizeBaseUrl(_urlCtrl.text) == widget.config.baseUrl) {
      _urlCtrl.text = widget.config.baseUrl;
    }
    if (widget.active && !oldWidget.active) {
      _load();
      _loadConnections();
      _loadMemories();
    } else if (!widget.active && oldWidget.active && _revealedKey != null) {
      // Leaving Settings re-masks a revealed key.
      setState(() => _revealedKey = null);
    }
  }

  Future<void> _loadMemories() async {
    final gen = ++_memoriesGen;
    try {
      final list = await widget.api.getMemories();
      if (!mounted || gen != _memoriesGen) return;
      setState(() {
        _memories = list;
        _memoriesLoading = false;
        _memoriesFailed = false;
      });
    } catch (_) {
      if (!mounted || gen != _memoriesGen) return;
      // A failed load is not "nothing saved" — say so, with retry.
      setState(() {
        _memoriesLoading = false;
        _memoriesFailed = _memories.isEmpty;
      });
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
      // Clear only what was just saved — text typed while the save
      // was in flight is the next fact, not this one.
      if (_memoryKeyCtrl.text.trim() == key) _memoryKeyCtrl.clear();
      if (_memoryValueCtrl.text.trim() == value) _memoryValueCtrl.clear();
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
    final gen = ++_connectionsGen;
    try {
      final list = await widget.api.getConnections();
      if (!mounted || gen != _connectionsGen) return;
      setState(() {
        _connections = list;
        _connectionsLoading = false;
        _connectionsFailed = false;
      });
    } catch (_) {
      if (!mounted || gen != _connectionsGen) return;
      setState(() {
        _connectionsLoading = false;
        _connectionsFailed = _connections.isEmpty;
      });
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
      _revealedKey = null;
      _viewKeyError = null;
      if (!keepKey) _keyCtrl.clear();
      _keySet = s?.providerKeySet[provider] ?? false;
      _keyMasked = s?.providerKeyMasked[provider] ?? '';
      final savedModel = s?.providerModels[provider] ?? '';
      _modelCtrl.text = savedModel.isNotEmpty ? savedModel : meta.model;
      _testMessage = null;
    });
  }

  Future<void> _load({int? genAtLoad}) async {
    genAtLoad ??= _editGen;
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
          _provider = _providers.containsKey(s.provider)
              ? s.provider
              : 'gemini';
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

  /// "View" on the saved key: one explicit tap fetches it
  /// (POST /settings/view-key) and shows it until Hide. Nothing
  /// is fetched before that tap.
  Future<void> _viewKey() async {
    final provider = _provider;
    setState(() {
      _viewingKey = true;
      _viewKeyError = null;
    });
    try {
      final key = await widget.api.viewProviderKey(provider);
      if (!mounted) return;
      if (_provider != provider) {
        // Switched provider mid-fetch: never show one provider's
        // key under another provider's name.
        setState(() => _viewingKey = false);
        return;
      }
      setState(() {
        _viewingKey = false;
        _revealedKey = key;
      });
    } catch (e) {
      if (!mounted) return;
      setState(() {
        _viewingKey = false;
        // Same guard as the success path: no stale error under a
        // provider the user switched to meanwhile.
        if (_provider == provider) {
          _viewKeyError =
              "Couldn't show the key — this server may not support "
              'viewing it yet. It stays masked.';
        }
      });
    }
  }

  /// Remove the saved key — only after an explicit Confirm in the
  /// dialog. Cancel keeps the key exactly as it was. A saved key
  /// otherwise stays saved until another key is pasted + saved.
  Future<void> _removeKey() async {
    final provider = _provider;
    final label = _providers[provider]?.label ?? 'Gemini';
    final ok = await showDialog<bool>(
      context: context,
      builder: (dialogContext) => AlertDialog(
        title: const Text('Remove saved key?'),
        content: Text(
          'Remove the saved $label API key? Linda won\'t be able to '
          'chat with $label until a new key is saved.',
        ),
        actions: [
          TextButton(
            onPressed: () => Navigator.pop(dialogContext, false),
            child: const Text('Cancel'),
          ),
          FilledButton(
            onPressed: () => Navigator.pop(dialogContext, true),
            child: const Text('Confirm remove'),
          ),
        ],
      ),
    );
    if (ok != true || !mounted) return;
    final genAtRemove = _editGen;
    setState(() => _removingKey = true);
    try {
      await widget.api.updateSettings({'${provider}_api_key': ''});
      if (!mounted) return;
      setState(() {
        _removingKey = false;
        _revealedKey = null;
        _viewKeyError = null;
        _message = '$label key removed.';
        _messageIsError = false;
      });
      await _load(genAtLoad: genAtRemove);
    } catch (e) {
      if (!mounted) return;
      setState(() {
        _removingKey = false;
        _message = e.toString();
        _messageIsError = true;
      });
    }
  }

  void _hideKey() {
    setState(() {
      _revealedKey = null;
      _viewKeyError = null;
    });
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
    if (_settings != null &&
        (maxSteps == null || maxSteps < 1 || maxSteps > 50)) {
      setState(() {
        _message = 'Max steps must be between 1 and 50.';
        _messageIsError = true;
      });
      return;
    }
    if (_settings != null && _modelCtrl.text.trim().isEmpty) {
      setState(() {
        _message = 'Model name cannot be empty.';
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
    try {
      await config.save();
    } catch (_) {
      if (!mounted) return;
      setState(() {
        _saving = false;
        _message = "Couldn't save the server connection on this phone.";
        _messageIsError = true;
      });
      return;
    }
    widget.api.updateConfig(config);
    widget.onConfigChanged(config);
    if (!mounted) return;

    if (_settings == null) {
      // Settings never loaded (server was unreachable at open), so
      // the form is showing defaults — writing them would overwrite
      // the server's real provider/model/approval settings. Save
      // only the connection, load the real settings, and let the
      // user review before saving again.
      await _load();
      if (!mounted) return;
      setState(() {
        _saving = false;
        if (_settings != null) {
          _message =
              'Connection saved — settings loaded. Review them, then tap Save settings.';
          _messageIsError = false;
        }
      });
      return;
    }

    // The rest goes to the server (same as the PWA). The key/model
    // fields always belong to the selected provider.
    final payload = <String, dynamic>{
      'provider': _provider,
      'approval_mode': _approval,
      'browser_headless': _browser == 'headless',
      'max_agent_steps': maxSteps ?? 15,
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
        _revealedKey = null;
        _viewKeyError = null;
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
      padding: const EdgeInsets.only(top: 22, bottom: 8),
      child: Row(
        children: [
          Container(
            width: 4,
            height: 18,
            decoration: BoxDecoration(
              gradient: LindaTheme.accentGradient,
              borderRadius: BorderRadius.circular(999),
            ),
          ),
          const SizedBox(width: 8),
          Text(
            title,
            style: const TextStyle(
              fontSize: 16,
              fontWeight: FontWeight.w800,
              letterSpacing: -0.2,
            ),
          ),
        ],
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

  (Color, Color, String) _connectionPill(ConnectionStatus c) {
    switch (c.status) {
      case 'connected':
        return (const Color(0xFFDCFCE7), LindaTheme.green, 'Connected');
      case 'incomplete':
        return (const Color(0xFFFEF3C7), LindaTheme.amber, 'Setup incomplete');
      default:
        return (
          LindaTheme.isDark(context)
              ? const Color(0xFF2A3358)
              : const Color(0xFFF1F5F9),
          LindaTheme.mutedFor(context),
          'Not connected',
        );
    }
  }

  Widget _statusPill(ConnectionStatus c) {
    final (bg, fg, label) = _connectionPill(c);
    return Container(
      padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 4),
      decoration: BoxDecoration(
        color: bg,
        borderRadius: BorderRadius.circular(999),
      ),
      child: Text(
        label,
        style: TextStyle(fontSize: 11, fontWeight: FontWeight.w600, color: fg),
      ),
    );
  }

  /// One row in Settings > Connections: name + status pill only.
  /// Tapping opens that connection's detail sheet — the detail
  /// (and Connect/Manage) lives there, not inline in the list.
  /// Connections appear ONLY here in Settings, nowhere else.
  Widget _connectionRow(ConnectionStatus c) {
    return Container(
      margin: const EdgeInsets.only(bottom: 8),
      decoration: LindaTheme.glassDecoration(context, radius: 16),
      child: ListTile(
        shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(16)),
        title: Text(
          c.name,
          style: const TextStyle(fontSize: 14, fontWeight: FontWeight.w700),
        ),
        trailing: Row(
          mainAxisSize: MainAxisSize.min,
          children: [
            _statusPill(c),
            const SizedBox(width: 4),
            Transform.rotate(
              angle: -1.5707963,
              child: LindaIcon(
                'chevron_down',
                size: 18,
                color: LindaTheme.mutedFor(context),
              ),
            ),
          ],
        ),
        onTap: () => _showConnectionDetail(c),
      ),
    );
  }

  /// Connection detail (tap a row in Settings > Connections):
  /// status, what the server reports, the fix hint, and how to
  /// connect. WhatsApp/Instagram connect through the chat secure
  /// box (tell Linda to watch the platform's messages); Gmail
  /// needs the one-time terminal auth — nothing is faked.
  void _showConnectionDetail(ConnectionStatus c) {
    final String howTo;
    if (c.id == 'gmail') {
      howTo =
          'One-time setup: in the project folder (venv active) run:\n\n'
          'python -m backend.app.gmail.auth\n\n'
          "Google's consent screen opens — click Allow once. "
          'Full steps are in GMAIL_SETUP.md.';
    } else {
      final String platform = c.id == 'whatsapp' ? 'WhatsApp' : 'Instagram';
      howTo =
          "In chat, tell Linda: 'watch my $platform messages' — "
          "she'll open the secure box for the token. Auto-reply "
          'starts as soon as you save it.';
    }
    showModalBottomSheet<void>(
      context: context,
      isScrollControlled: true,
      backgroundColor: Colors.transparent,
      builder: (sheetContext) {
        return Container(
          decoration: BoxDecoration(
            color: LindaTheme.sheetFor(sheetContext),
            borderRadius: const BorderRadius.vertical(top: Radius.circular(24)),
            border: Border.all(
              color: LindaTheme.borderFor(sheetContext),
              width: 0.75,
            ),
          ),
          padding: EdgeInsets.fromLTRB(
            18,
            12,
            18,
            18 + MediaQuery.of(sheetContext).padding.bottom,
          ),
          child: Column(
            mainAxisSize: MainAxisSize.min,
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Center(
                child: Container(
                  width: 42,
                  height: 4,
                  decoration: BoxDecoration(
                    color: LindaTheme.mutedFor(
                      sheetContext,
                    ).withValues(alpha: 0.35),
                    borderRadius: BorderRadius.circular(999),
                  ),
                ),
              ),
              const SizedBox(height: 14),
              Row(
                children: [
                  Expanded(
                    child: Text(
                      c.name,
                      style: const TextStyle(
                        fontSize: 17,
                        fontWeight: FontWeight.w800,
                        letterSpacing: -0.2,
                      ),
                    ),
                  ),
                  _statusPill(c),
                  IconButton(
                    icon: const LindaIcon('close', size: 18),
                    tooltip: 'Close',
                    onPressed: () => Navigator.pop(sheetContext),
                  ),
                ],
              ),
              if (c.detail.isNotEmpty) ...[
                const SizedBox(height: 6),
                Text(
                  c.detail,
                  style: TextStyle(
                    color: LindaTheme.mutedFor(sheetContext),
                    fontSize: 13,
                    height: 1.45,
                  ),
                ),
              ],
              if (c.hint.isNotEmpty) ...[
                const SizedBox(height: 10),
                Container(
                  width: double.infinity,
                  padding: const EdgeInsets.all(10),
                  decoration: BoxDecoration(
                    color: LindaTheme.isDark(sheetContext)
                        ? const Color(0xFF3A2F10)
                        : const Color(0xFFFEF3C7),
                    borderRadius: BorderRadius.circular(12),
                  ),
                  child: Text(
                    c.hint,
                    style: const TextStyle(fontSize: 12.5, height: 1.4),
                  ),
                ),
              ],
              const SizedBox(height: 12),
              Text(
                c.status == 'connected' ? 'Manage' : 'How to connect',
                style: const TextStyle(
                  fontSize: 13,
                  fontWeight: FontWeight.w700,
                ),
              ),
              const SizedBox(height: 4),
              Text(
                howTo,
                style: TextStyle(
                  color: LindaTheme.mutedFor(sheetContext),
                  fontSize: 13,
                  height: 1.45,
                ),
              ),
              if (c.id != 'gmail') ...[
                const SizedBox(height: 14),
                SizedBox(
                  width: double.infinity,
                  child: FilledButton(
                    onPressed: () {
                      Navigator.pop(sheetContext);
                      widget.onOpenChat?.call();
                    },
                    child: const Text('Go to chat'),
                  ),
                ),
              ],
            ],
          ),
        );
      },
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
          // Keyed by provider: initialValue alone does not follow a
          // programmatic switch (pasting a gsk_ key auto-switches
          // to Groq, but the dropdown kept showing Gemini).
          key: ValueKey('provider-$_provider'),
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
        if (_keySet) ...[
          Container(
            width: double.infinity,
            padding: const EdgeInsets.fromLTRB(14, 10, 8, 10),
            decoration: LindaTheme.glassDecoration(context, radius: 14),
            child: Row(
              children: [
                const LindaIcon('lock', size: 17),
                const SizedBox(width: 9),
                Expanded(
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      const Text(
                        'Saved key',
                        style: TextStyle(
                          fontSize: 11,
                          fontWeight: FontWeight.w600,
                        ),
                      ),
                      const SizedBox(height: 2),
                      if (_revealedKey != null)
                        SelectableText(
                          _revealedKey!,
                          style: const TextStyle(
                            fontSize: 13,
                            fontFamily: 'monospace',
                          ),
                        )
                      else
                        Text(
                          // Masked by default: eight dots, never the
                          // real key, until View is tapped.
                          '••••••••'
                          '${_keyMasked.isNotEmpty ? '  ($_keyMasked)' : ''}',
                          style: TextStyle(
                            fontSize: 13,
                            color: LindaTheme.mutedFor(context),
                          ),
                        ),
                    ],
                  ),
                ),
                TextButton(
                  onPressed: _viewingKey
                      ? null
                      : (_revealedKey != null ? _hideKey : _viewKey),
                  child: Text(
                    _viewingKey
                        ? 'Loading…'
                        : (_revealedKey != null ? 'Hide' : 'View'),
                  ),
                ),
                TextButton(
                  onPressed: _removingKey ? null : _removeKey,
                  child: Text(_removingKey ? 'Removing…' : 'Remove'),
                ),
              ],
            ),
          ),
          if (_viewKeyError != null)
            Padding(
              padding: const EdgeInsets.only(top: 6),
              child: Text(
                _viewKeyError!,
                style: const TextStyle(color: LindaTheme.danger, fontSize: 12),
              ),
            ),
          const SizedBox(height: 10),
        ],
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
            hintText: _keySet
                ? 'Paste a new key to replace the saved one'
                : 'Paste your API key',
          ),
        ),
        if (_keySet)
          Padding(
            padding: const EdgeInsets.only(top: 5),
            child: Text(
              'To replace the key: clear this field, paste the new '
              'key, then tap Save settings. Leaving it empty keeps '
              'the saved key.',
              style: TextStyle(
                color: LindaTheme.mutedFor(context),
                fontSize: 12,
              ),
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
          'WhatsApp, Instagram and Gmail — tap one to see its detail and how to connect. Tokens are never shown here.',
          style: TextStyle(color: LindaTheme.mutedFor(context), fontSize: 13),
        ),
        const SizedBox(height: 10),
        if (_connectionsLoading)
          const Center(child: CircularProgressIndicator())
        else if (_connections.isEmpty)
          Row(
            children: [
              Expanded(
                child: Text(
                  _connectionsFailed
                      ? "Couldn't load connections — is the server running?"
                      : 'No connections reported by the server.',
                  style: TextStyle(
                    color: LindaTheme.mutedFor(context),
                    fontSize: 13,
                  ),
                ),
              ),
              TextButton(
                onPressed: _loadConnections,
                child: const Text('Retry'),
              ),
            ],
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
        else if (_memoriesFailed && _memories.isEmpty)
          Row(
            children: [
              Expanded(
                child: Text(
                  "Couldn't load saved facts — is the server running?",
                  style: TextStyle(
                    color: LindaTheme.mutedFor(context),
                    fontSize: 13,
                  ),
                ),
              ),
              TextButton(onPressed: _loadMemories, child: const Text('Retry')),
            ],
          )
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
