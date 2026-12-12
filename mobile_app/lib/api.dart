import 'dart:convert';
import 'dart:typed_data';

import 'package:http/http.dart' as http;

import 'storage.dart';

/// Error the UI can show as-is (already a short Hinglish message).
class ApiException implements Exception {
  ApiException(this.message, {this.statusCode});

  final String message;
  final int? statusCode;

  bool get isAuthError => statusCode == 401;

  @override
  String toString() => message;
}

// ---------------------------------------------------------------------------
// Models — mirror the FastAPI JSON exactly (see backend/app/main.py).
// ---------------------------------------------------------------------------

class TaskStep {
  TaskStep({
    required this.n,
    required this.action,
    required this.thought,
    required this.result,
    this.shot,
  });

  factory TaskStep.fromJson(Map<String, dynamic> j) {
    return TaskStep(
      n: (j['n'] as num?)?.toInt() ?? 0,
      action: (j['action'] as String?) ?? '',
      thought: (j['thought'] as String?) ?? '',
      result: (j['result'] as String?) ?? '',
      // Browser steps carry a live screenshot URL ("/browser/shot?t=...").
      shot: j['shot'] as String?,
    );
  }

  final int n;
  final String action;
  final String thought;
  final String result;
  final String? shot;
}

/// One tab in the in-chat browser (GET /browser/state -> tabs[]).
/// The server may send the id as a number or a string; it is kept
/// verbatim in [rawId] so switch/close echo it back in the same
/// shape the server issued.
class BrowserTab {
  BrowserTab({
    required this.rawId,
    required this.url,
    required this.title,
    required this.active,
  });

  factory BrowserTab.fromJson(Map<String, dynamic> j) {
    return BrowserTab(
      rawId: j['id'],
      url: (j['url'] as String?) ?? '',
      title: (j['title'] as String?) ?? '',
      active: j['active'] == true,
    );
  }

  final Object? rawId;
  final String url;
  final String title;
  final bool active;

  String get id => rawId?.toString() ?? '';

  /// What the tab bar shows: page title, else host, else "New tab".
  String get label {
    if (title.trim().isNotEmpty) return title.trim();
    final host = Uri.tryParse(url)?.host ?? '';
    return host.isNotEmpty ? host : 'New tab';
  }
}

/// State of the in-chat browser panel (GET /browser/state).
/// Newer servers also send tabs[] + active_tab; older ones omit
/// them, and the panel simply shows no tab bar.
class BrowserState {
  BrowserState({
    required this.open,
    required this.url,
    required this.title,
    required this.userControlled,
    this.tabs = const [],
    this.activeTabId,
  });

  factory BrowserState.fromJson(Map<String, dynamic> j) {
    return BrowserState(
      open: j['open'] == true,
      url: (j['url'] as String?) ?? '',
      title: (j['title'] as String?) ?? '',
      userControlled: j['user_controlled'] == true,
      tabs: ((j['tabs'] as List?) ?? [])
          .whereType<Map<String, dynamic>>()
          .map(BrowserTab.fromJson)
          .toList(),
      activeTabId: j['active_tab']?.toString(),
    );
  }

  final bool open;
  final String url;
  final String title;
  final bool userControlled;
  final List<BrowserTab> tabs;
  final String? activeTabId;
}

class PendingApproval {
  PendingApproval({required this.action, required this.detail});

  factory PendingApproval.fromJson(Map<String, dynamic> j) {
    return PendingApproval(
      action: (j['action'] as String?) ?? '',
      detail: (j['detail'] as String?) ?? '',
    );
  }

  final String action;
  final String detail;
}

/// One saved chat message (v0.9 — the transcript the server keeps so
/// the chat survives closing and reopening the app).
class ChatHistoryMessage {
  ChatHistoryMessage({required this.role, required this.text});

  factory ChatHistoryMessage.fromJson(Map<String, dynamic> j) {
    return ChatHistoryMessage(
      role: (j['role'] as String?) ?? '',
      text: (j['text'] as String?) ?? '',
    );
  }

  final String role; // user | agent
  final String text;
}

/// One side chat (conversation) — its own transcript on the server.
class Conversation {
  Conversation({
    required this.id,
    required this.title,
    required this.createdAt,
    required this.updatedAt,
    required this.messageCount,
  });

  factory Conversation.fromJson(Map<String, dynamic> j) {
    return Conversation(
      id: (j['id'] as num?)?.toInt() ?? 0,
      title: (j['title'] as String?) ?? 'New chat',
      createdAt: (j['created_at'] as String?) ?? '',
      updatedAt: (j['updated_at'] as String?) ?? '',
      messageCount: (j['message_count'] as num?)?.toInt() ?? 0,
    );
  }

  final int id;
  final String title;
  final String createdAt;
  final String updatedAt;
  final int messageCount;
}

class LindaTask {
  LindaTask({
    required this.id,
    required this.message,
    required this.status,
    required this.steps,
    required this.result,
    required this.error,
    required this.createdAt,
    required this.pendingApproval,
    this.partialKind,
    this.partialText,
  });

  factory LindaTask.fromJson(Map<String, dynamic> j) {
    final partial = j['partial'] as Map<String, dynamic>?;
    return LindaTask(
      id: (j['id'] as String?) ?? '',
      message: (j['message'] as String?) ?? '',
      status: (j['status'] as String?) ?? '',
      steps: ((j['steps'] as List?) ?? [])
          .map((s) => TaskStep.fromJson(s as Map<String, dynamic>))
          .toList(),
      result: j['result'] as String?,
      error: j['error'] as String?,
      createdAt: (j['created_at'] as String?) ?? '',
      pendingApproval: j['pending_approval'] == null
          ? null
          : PendingApproval.fromJson(
              j['pending_approval'] as Map<String, dynamic>,
            ),
      partialKind: partial?['kind'] as String?,
      partialText: partial?['text'] as String?,
    );
  }

  final String id;
  final String message;
  final String status; // running | waiting_approval | done | error | stopped
  final List<TaskStep> steps;
  final String? result;
  final String? error;
  final String createdAt;
  final PendingApproval? pendingApproval;

  /// The user-visible slice of the reply still streaming in:
  /// kind "answer" (the reply text) or "thought" (the plan line).
  /// Null when nothing is streaming (or on an older server).
  final String? partialKind;
  final String? partialText;

  bool get isFinished =>
      status == 'done' || status == 'error' || status == 'stopped';
}

/// One saved fact from GET /memory ("What Linda remembers about you").
class MemoryFact {
  MemoryFact({required this.key, required this.value, required this.updatedAt});

  factory MemoryFact.fromJson(Map<String, dynamic> j) {
    return MemoryFact(
      key: (j['key'] as String?) ?? '',
      value: (j['value'] as String?) ?? '',
      updatedAt: (j['updated_at'] as String?) ?? '',
    );
  }

  final String key;
  final String value;
  final String updatedAt;
}

class ConnectionStatus {
  ConnectionStatus({
    required this.id,
    required this.name,
    required this.status,
    required this.detail,
    required this.hint,
  });

  factory ConnectionStatus.fromJson(Map<String, dynamic> j) {
    return ConnectionStatus(
      id: (j['id'] as String?) ?? '',
      name: (j['name'] as String?) ?? '',
      status: (j['status'] as String?) ?? 'not_connected',
      detail: (j['detail'] as String?) ?? '',
      hint: (j['hint'] as String?) ?? '',
    );
  }

  final String id; // whatsapp | instagram | gmail
  final String name;
  final String status; // connected | incomplete | not_connected
  final String detail;
  final String hint;
}

/// One finished task from the saved log (GET /tasks/history) — the
/// durable history that survives a server restart, unlike GET /tasks
/// (in-memory). Shape: {id, task, result, status, created_at}.
class TaskHistoryEntry {
  TaskHistoryEntry({
    required this.id,
    required this.task,
    required this.result,
    required this.status,
    required this.createdAt,
  });

  factory TaskHistoryEntry.fromJson(Map<String, dynamic> j) {
    return TaskHistoryEntry(
      id: (j['id'] as String?) ?? '',
      task: (j['task'] as String?) ?? '',
      result: (j['result'] as String?) ?? '',
      status: (j['status'] as String?) ?? '',
      createdAt: (j['created_at'] as String?) ?? '',
    );
  }

  final String id;
  final String task;
  final String result;
  final String status; // done | error | stopped
  final String createdAt;
}

class HealthCheck {
  HealthCheck({
    required this.id,
    required this.label,
    required this.status,
    required this.detail,
    required this.hint,
  });

  factory HealthCheck.fromJson(Map<String, dynamic> j) {
    return HealthCheck(
      id: (j['id'] as String?) ?? '',
      label: (j['label'] as String?) ?? '',
      status: (j['status'] as String?) ?? '',
      detail: (j['detail'] as String?) ?? '',
      hint: (j['hint'] as String?) ?? '',
    );
  }

  final String id;
  final String label;
  final String status; // ok | fail | skip
  final String detail;
  final String hint;
}

/// Full result of GET /health/detailed: overall status, the checks,
/// and (on a newer server) how long the server has been up, in
/// seconds. Older servers omit uptime_seconds — it stays null and
/// the Uptime row is simply left out, never invented.
class HealthDetailed {
  HealthDetailed({
    required this.allOk,
    required this.checks,
    this.uptimeSeconds,
  });

  factory HealthDetailed.fromJson(Map<String, dynamic> j) {
    return HealthDetailed(
      allOk: j['all_ok'] as bool? ?? false,
      checks: ((j['checks'] as List?) ?? [])
          .map((c) => HealthCheck.fromJson(c as Map<String, dynamic>))
          .toList(),
      uptimeSeconds: (j['uptime_seconds'] as num?)?.toInt(),
    );
  }

  final bool allOk;
  final List<HealthCheck> checks;
  final int? uptimeSeconds;
}

class AppSettings {
  AppSettings({
    required this.provider,
    required this.providerLabel,
    required this.model,
    required this.keySet,
    required this.keyMasked,
    required this.providerKeySet,
    required this.providerKeyMasked,
    required this.providerModels,
    required this.geminiModel,
    required this.geminiKeySet,
    required this.geminiKeyMasked,
    required this.approvalMode,
    required this.browserHeadless,
    required this.maxAgentSteps,
    // No messaging fields (v0.7): WhatsApp/Instagram auto-reply is
    // controlled by talking to Linda in chat; tokens live in .env only.
  });

  factory AppSettings.fromJson(Map<String, dynamic> j) {
    final provider = (j['provider'] as String?) ?? 'gemini';
    // Per-provider fields ("groq_key_set", ...); older servers only
    // send the gemini_* fields, so fall back to those.
    final keySet =
        (j['${provider}_key_set'] as bool?) ??
        (j['key_set'] as bool?) ??
        (j['gemini_key_set'] as bool?) ??
        false;
    final keyMasked =
        (j['${provider}_key_masked'] as String?) ??
        (j['key_masked'] as String?) ??
        (j['gemini_api_key_masked'] as String?) ??
        '';
    final model =
        (j['model'] as String?) ??
        (j['${provider}_model'] as String?) ??
        (j['gemini_model'] as String?) ??
        '';
    // Per-provider state, so the Settings screen can switch providers
    // without another round-trip (older servers send gemini_* only).
    const ids = ['gemini', 'groq', 'openrouter', 'anthropic', 'openai'];
    final providerKeySet = <String, bool>{
      for (final id in ids)
        id: (j['${id}_key_set'] as bool?) ?? (id == 'gemini' ? keySet : false),
    };
    final providerKeyMasked = <String, String>{
      for (final id in ids)
        id:
            (j['${id}_key_masked'] as String?) ??
            (id == 'gemini' ? keyMasked : ''),
    };
    final providerModels = <String, String>{
      for (final id in ids) id: (j['${id}_model'] as String?) ?? '',
    };
    return AppSettings(
      provider: provider,
      providerLabel: (j['provider_label'] as String?) ?? provider,
      model: model,
      keySet: keySet,
      keyMasked: keyMasked,
      providerKeySet: providerKeySet,
      providerKeyMasked: providerKeyMasked,
      providerModels: providerModels,
      geminiModel: (j['gemini_model'] as String?) ?? '',
      geminiKeySet: (j['gemini_key_set'] as bool?) ?? false,
      geminiKeyMasked: (j['gemini_api_key_masked'] as String?) ?? '',
      approvalMode: (j['approval_mode'] as String?) ?? 'auto',
      browserHeadless: (j['browser_headless'] as bool?) ?? false,
      maxAgentSteps: (j['max_agent_steps'] as num?)?.toInt() ?? 15,
    );
  }

  /// Active brain provider id ("gemini" / "groq" / "openrouter" /
  /// "anthropic" / "openai") + its display label, model and key state.
  final String provider;
  final String providerLabel;
  final String model;
  final bool keySet;
  final String keyMasked;

  /// Per-provider key/model state for every provider id above.
  final Map<String, bool> providerKeySet;
  final Map<String, String> providerKeyMasked;
  final Map<String, String> providerModels;
  final String geminiModel;
  final bool geminiKeySet;
  final String geminiKeyMasked;
  final String approvalMode;
  final bool browserHeadless;
  final int maxAgentSteps;
}

/// A pending secure-box credential request (v0.7): the user enabled a
/// messaging platform in chat, and these fields are still missing. Only
/// field NAMES come over the wire — never any secret value.
class MessagingPending {
  MessagingPending({required this.platform, required this.fields});

  factory MessagingPending.fromJson(Map<String, dynamic> j) {
    return MessagingPending(
      platform: (j['platform'] as String?) ?? '',
      fields: ((j['fields'] as List?) ?? []).map((f) => f.toString()).toList(),
    );
  }

  final String platform; // whatsapp | instagram
  final List<String> fields; // token | target_id | verify_token | app_secret

  String get key => '$platform:${[...fields]..sort()}';
}

/// Result of saving credentials from the secure box.
class CredentialsResult {
  CredentialsResult({
    required this.enabled,
    required this.stillMissing,
    required this.message,
  });

  factory CredentialsResult.fromJson(Map<String, dynamic> j) {
    return CredentialsResult(
      enabled: (j['enabled'] as bool?) ?? false,
      stillMissing: ((j['still_missing'] as List?) ?? [])
          .map((f) => f.toString())
          .toList(),
      message: (j['message'] as String?) ?? 'Saved.',
    );
  }

  final bool enabled;
  final List<String> stillMissing;
  final String message;
}

// ---------------------------------------------------------------------------
// Client — same endpoints the PWA uses, nothing else.
// ---------------------------------------------------------------------------

class ApiClient {
  ApiClient(ServerConfig config) : _config = config;

  ServerConfig _config;

  String get baseUrl => _config.baseUrl;

  void updateConfig(ServerConfig config) {
    _config = config;
  }

  Map<String, String> get _headers {
    final headers = <String, String>{'Content-Type': 'application/json'};
    if (_config.apiToken.isNotEmpty) {
      headers['Authorization'] = 'Bearer ${_config.apiToken}';
    }
    return headers;
  }

  Uri _uri(String path) {
    final base = _config.baseUrl.endsWith('/')
        ? _config.baseUrl.substring(0, _config.baseUrl.length - 1)
        : _config.baseUrl;
    return Uri.parse('$base$path');
  }

  /// Fetch a browser-step screenshot (PNG bytes) for the live view.
  /// Best-effort: returns null on any failure instead of throwing.
  Future<Uint8List?> fetchShot(String path) async {
    try {
      final resp = await http
          .get(_uri(path), headers: _headers)
          .timeout(const Duration(seconds: 15));
      if (resp.statusCode != 200) return null;
      return resp.bodyBytes;
    } catch (_) {
      return null;
    }
  }

  /// Current browser-panel state. Best-effort: null on any failure.
  Future<BrowserState?> browserState() async {
    try {
      final data = await _get('/browser/state');
      if (data is Map<String, dynamic>) return BrowserState.fromJson(data);
      return null;
    } catch (_) {
      return null;
    }
  }

  /// Take control of the browser panel / give it back ("take"/"release").
  Future<BrowserState?> browserControl(String action) async {
    try {
      final data = await _post('/browser/control', {'action': action});
      if (data is Map<String, dynamic>) return BrowserState.fromJson(data);
      return null;
    } catch (_) {
      return null;
    }
  }

  /// Forward one panel interaction into the page. Types: click
  /// (x/y), type (text), key (key), scroll (dy), navigate (text =
  /// address), back, forward, reload, new_tab (optional text =
  /// address), close_tab / switch_tab (tab_id). Only honoured while
  /// the user has control.
  Future<BrowserState?> browserInput(Map<String, dynamic> input) async {
    try {
      final data = await _post('/browser/input', input);
      if (data is Map<String, dynamic>) return BrowserState.fromJson(data);
      return null;
    } catch (_) {
      return null;
    }
  }

  /// Stop the running task from the browser panel ("Stop task").
  /// Best-effort: returns the server's {ok, stopped, message} map, or
  /// null on any failure.
  Future<Map<String, dynamic>?> browserStop() async {
    try {
      final data = await _post('/browser/stop');
      if (data is Map<String, dynamic>) return data;
      return null;
    } catch (_) {
      return null;
    }
  }

  dynamic _decode(http.Response resp) {
    final body = resp.body.isEmpty ? '{}' : resp.body;
    final data = jsonDecode(body);
    if (resp.statusCode >= 400) {
      final detail = (data is Map && data['detail'] is String)
          ? data['detail'] as String
          : 'Server error (${resp.statusCode}).';
      throw ApiException(detail, statusCode: resp.statusCode);
    }
    return data;
  }

  Future<dynamic> _get(String path) async {
    try {
      final resp = await http
          .get(_uri(path), headers: _headers)
          .timeout(const Duration(seconds: 20));
      return _decode(resp);
    } on ApiException {
      rethrow;
    } catch (_) {
      throw ApiException(
        "Can't reach the server — is it running? "
        'Check the Server URL in Settings.',
      );
    }
  }

  Future<dynamic> _post(String path, [Map<String, dynamic>? body]) async {
    try {
      final resp = await http
          .post(
            _uri(path),
            headers: _headers,
            body: body == null ? null : jsonEncode(body),
          )
          .timeout(const Duration(seconds: 30));
      return _decode(resp);
    } on ApiException {
      rethrow;
    } catch (_) {
      throw ApiException(
        "Can't reach the server — is it running? "
        'Check the Server URL in Settings.',
      );
    }
  }

  Future<dynamic> _delete(String path) async {
    try {
      final resp = await http
          .delete(_uri(path), headers: _headers)
          .timeout(const Duration(seconds: 20));
      return _decode(resp);
    } on ApiException {
      rethrow;
    } catch (_) {
      throw ApiException(
        "Can't reach the server — is it running? "
        'Check the Server URL in Settings.',
      );
    }
  }

  Future<dynamic> _patch(String path, Map<String, dynamic> body) async {
    try {
      final resp = await http
          .patch(_uri(path), headers: _headers, body: jsonEncode(body))
          .timeout(const Duration(seconds: 20));
      return _decode(resp);
    } on ApiException {
      rethrow;
    } catch (_) {
      throw ApiException(
        "Can't reach the server — is it running? "
        'Check the Server URL in Settings.',
      );
    }
  }

  Future<Map<String, dynamic>> getHealth() async {
    final data = await _get('/health');
    return data as Map<String, dynamic>;
  }

  Future<HealthDetailed> getHealthDetailed() async {
    final data = await _get('/health/detailed') as Map<String, dynamic>;
    return HealthDetailed.fromJson(data);
  }

  /// WhatsApp / Instagram / Gmail connection state (GET /connections).
  /// status is "connected" | "incomplete" | "not_connected".
  /// Saved facts (Settings "What Linda remembers about you").
  Future<List<MemoryFact>> getMemories() async {
    final data = await _get('/memory') as Map<String, dynamic>;
    return ((data['memories'] as List?) ?? [])
        .map((m) => MemoryFact.fromJson(m as Map<String, dynamic>))
        .toList();
  }

  /// Save/update one fact; returns the refreshed list.
  Future<List<MemoryFact>> addMemory(String key, String value) async {
    final data =
        await _post('/memory', {'key': key, 'value': value})
            as Map<String, dynamic>;
    return ((data['memories'] as List?) ?? [])
        .map((m) => MemoryFact.fromJson(m as Map<String, dynamic>))
        .toList();
  }

  /// Forget one fact; returns the refreshed list.
  Future<List<MemoryFact>> deleteMemory(String key) async {
    final data =
        await _delete('/memory/${Uri.encodeComponent(key)}')
            as Map<String, dynamic>;
    return ((data['memories'] as List?) ?? [])
        .map((m) => MemoryFact.fromJson(m as Map<String, dynamic>))
        .toList();
  }

  Future<List<ConnectionStatus>> getConnections() async {
    final data = await _get('/connections') as Map<String, dynamic>;
    return ((data['connections'] as List?) ?? [])
        .map((c) => ConnectionStatus.fromJson(c as Map<String, dynamic>))
        .toList();
  }

  Future<AppSettings> getSettings() async {
    final data = await _get('/settings');
    return AppSettings.fromJson(data as Map<String, dynamic>);
  }

  Future<void> updateSettings(Map<String, dynamic> values) async {
    await _post('/settings', values);
  }

  /// Settings "Test key": one tiny call with the SAVED key of a
  /// provider. Returns (ok, message) — a rejected key is a test
  /// result, not an exception.
  Future<(bool, String)> testProvider(String provider) async {
    final data =
        await _post('/settings/test-provider', {'provider': provider})
            as Map<String, dynamic>;
    return (
      (data['ok'] as bool?) ?? false,
      (data['message'] as String?) ?? 'Test finished.',
    );
  }

  /// Settings "View" on a saved key: POST /settings/view-key
  /// {provider} -> {provider, key}. Called ONLY on the user's
  /// explicit tap; the returned key is shown on screen and never
  /// stored or logged by the app. Throws ApiException on an older
  /// server without this endpoint (the key then stays masked).
  Future<String> viewProviderKey(String provider) async {
    final data =
        await _post('/settings/view-key', {'provider': provider})
            as Map<String, dynamic>;
    final key = (data['key'] as String?) ?? '';
    if (key.isEmpty) {
      throw ApiException('No saved key for this provider yet.');
    }
    return key;
  }

  /// Start a task in a side chat. Returns (taskId, conversationId).
  /// With [newConversation] (fresh chat on first open / New chat) the
  /// server creates that chat on this first message instead of using
  /// the most recent old chat.
  Future<(String, int?)> startChat(
    String message, {
    int? conversationId,
    bool newConversation = false,
  }) async {
    final data = await _post('/chat', {
      'message': message,
      'conversation_id': conversationId,
      'new_conversation': newConversation,
    });
    final map = data as Map<String, dynamic>;
    final taskId = map['task_id'] as String?;
    if (taskId == null || taskId.isEmpty) {
      throw ApiException("Couldn't start the task.");
    }
    return (taskId, (map['conversation_id'] as num?)?.toInt());
  }

  /// All side chats, most recently active first (server order).
  Future<List<Conversation>> getConversations() async {
    final data = await _get('/conversations') as Map<String, dynamic>;
    return ((data['conversations'] as List?) ?? [])
        .map((c) => Conversation.fromJson(c as Map<String, dynamic>))
        .toList();
  }

  /// Rename a side chat (PATCH /conversations/{id} {title}).
  /// Returns the server's stored title. Throws ApiException on an
  /// older server without this endpoint.
  Future<String> renameConversation(int id, String title) async {
    final data =
        await _patch('/conversations/$id', {'title': title})
            as Map<String, dynamic>;
    return (data['title'] as String?) ?? title;
  }

  /// Search side chats by title OR message text
  /// (GET /conversations/search?q=...). An empty query returns
  /// every chat. Throws ApiException on an older server without
  /// this endpoint — the caller falls back to filtering titles.
  Future<List<Conversation>> searchConversations(String query) async {
    final data =
        await _get('/conversations/search?q=${Uri.encodeQueryComponent(query)}')
            as Map<String, dynamic>;
    return ((data['conversations'] as List?) ?? [])
        .map((c) => Conversation.fromJson(c as Map<String, dynamic>))
        .toList();
  }

  /// Cut a chat's transcript back to its first [keep] messages,
  /// deleting that message and everything after it (used to edit an
  /// earlier message: truncate, then send the edited text). Throws
  /// ApiException on an older server without this endpoint.
  Future<void> truncateConversation(int id, int keep) async {
    await _post('/conversations/$id/truncate', {'keep': keep});
  }

  /// Start a new side chat. Returns its id.
  Future<int> createConversation() async {
    final data = await _post('/conversations') as Map<String, dynamic>;
    final id = (data['id'] as num?)?.toInt();
    if (id == null) throw ApiException("Couldn't create a new chat.");
    return id;
  }

  /// Delete a side chat and all its messages.
  Future<void> deleteConversation(int id) async {
    await _delete('/conversations/$id');
  }

  /// Saved transcript of one side chat, oldest first (v0.9). With no
  /// conversationId, the most recently active chat is used (created on
  /// first run). Returns (messages, resolvedConversationId). Empty
  /// message list when the chat has no history yet — the chat just
  /// starts with the welcome bubble.
  Future<(List<ChatHistoryMessage>, int?)> getChatHistory({
    int? conversationId,
  }) async {
    final path = conversationId == null
        ? '/chat/history'
        : '/chat/history?conversation_id=$conversationId';
    final data = await _get(path) as Map<String, dynamic>;
    final messages = ((data['messages'] as List?) ?? [])
        .map((m) => ChatHistoryMessage.fromJson(m as Map<String, dynamic>))
        .toList();
    return (messages, (data['conversation_id'] as num?)?.toInt());
  }

  Future<LindaTask> getTask(String taskId) async {
    final data = await _get('/tasks/$taskId');
    return LindaTask.fromJson(data as Map<String, dynamic>);
  }

  Future<List<LindaTask>> getTasks() async {
    final data = await _get('/tasks') as Map<String, dynamic>;
    return ((data['tasks'] as List?) ?? [])
        .map((t) => LindaTask.fromJson(t as Map<String, dynamic>))
        .toList();
  }

  /// Finished tasks from the saved log (GET /tasks/history) — the
  /// durable history for the Tasks tab's "Past tasks" section.
  /// Throws ApiException on an older server without this endpoint.
  Future<List<TaskHistoryEntry>> getTaskHistory({int limit = 50}) async {
    final data =
        await _get('/tasks/history?limit=$limit') as Map<String, dynamic>;
    return ((data['tasks'] as List?) ?? [])
        .map((t) => TaskHistoryEntry.fromJson(t as Map<String, dynamic>))
        .toList();
  }

  Future<void> approveTask(String taskId, bool approve) async {
    await _post('/tasks/$taskId/approve', {'approve': approve});
  }

  Future<void> stopTask(String taskId) async {
    await _post('/tasks/$taskId/stop');
  }

  Future<List<MessagingPending>> getMessagingPending() async {
    final data = await _get('/messaging/pending') as Map<String, dynamic>;
    return ((data['pending'] as List?) ?? [])
        .map((p) => MessagingPending.fromJson(p as Map<String, dynamic>))
        .toList();
  }

  Future<CredentialsResult> saveMessagingCredentials(
    String platform,
    Map<String, String> values,
  ) async {
    final data = await _post('/messaging/credentials', {
      'platform': platform,
      'values': values,
    });
    return CredentialsResult.fromJson(data as Map<String, dynamic>);
  }
}
