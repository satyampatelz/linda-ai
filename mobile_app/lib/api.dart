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

/// State of the in-chat browser panel (GET /browser/state).
class BrowserState {
  BrowserState({
    required this.open,
    required this.url,
    required this.title,
    required this.userControlled,
  });

  factory BrowserState.fromJson(Map<String, dynamic> j) {
    return BrowserState(
      open: j['open'] == true,
      url: (j['url'] as String?) ?? '',
      title: (j['title'] as String?) ?? '',
      userControlled: j['user_controlled'] == true,
    );
  }

  final bool open;
  final String url;
  final String title;
  final bool userControlled;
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
    required this.pinned,
  });

  factory Conversation.fromJson(Map<String, dynamic> j) {
    return Conversation(
      id: (j['id'] as num?)?.toInt() ?? 0,
      title: (j['title'] as String?) ?? 'New chat',
      createdAt: (j['created_at'] as String?) ?? '',
      updatedAt: (j['updated_at'] as String?) ?? '',
      messageCount: (j['message_count'] as num?)?.toInt() ?? 0,
      // Server sends 0/1 (older servers omit it entirely).
      pinned: j['pinned'] == 1 || j['pinned'] == true,
    );
  }

  final int id;
  final String title;
  final String createdAt;
  final String updatedAt;
  final int messageCount;
  final bool pinned;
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

/// One saved browser page (GET /browser/bookmarks).
class Bookmark {
  Bookmark({
    required this.id,
    required this.title,
    required this.url,
    required this.createdAt,
  });

  factory Bookmark.fromJson(Map<String, dynamic> j) {
    return Bookmark(
      id: (j['id'] as num?)?.toInt() ?? 0,
      title: (j['title'] as String?) ?? '',
      url: (j['url'] as String?) ?? '',
      createdAt: (j['created_at'] as String?) ?? '',
    );
  }

  final int id;
  final String title;
  final String url;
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
    final keySet = (j['${provider}_key_set'] as bool?)
        ?? (j['key_set'] as bool?)
        ?? (j['gemini_key_set'] as bool?)
        ?? false;
    final keyMasked = (j['${provider}_key_masked'] as String?)
        ?? (j['key_masked'] as String?)
        ?? (j['gemini_api_key_masked'] as String?)
        ?? '';
    final model = (j['model'] as String?)
        ?? (j['${provider}_model'] as String?)
        ?? (j['gemini_model'] as String?)
        ?? '';
    // Per-provider state, so the Settings screen can switch providers
    // without another round-trip (older servers send gemini_* only).
    const ids = ['gemini', 'groq', 'openrouter', 'anthropic', 'openai'];
    final providerKeySet = <String, bool>{
      for (final id in ids)
        id: (j['${id}_key_set'] as bool?) ?? (id == 'gemini' ? keySet : false),
    };
    final providerKeyMasked = <String, String>{
      for (final id in ids)
        id: (j['${id}_key_masked'] as String?)
            ?? (id == 'gemini' ? keyMasked : ''),
    };
    final providerModels = <String, String>{
      for (final id in ids)
        id: (j['${id}_model'] as String?) ?? '',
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
      maxAgentSteps: (j['max_agent_steps'] as num?)?.toInt() ?? 30,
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
      fields: ((j['fields'] as List?) ?? [])
          .map((f) => f.toString())
          .toList(),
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

  /// Forward one panel interaction (click/type/key/scroll) into the
  /// page. Only honoured while the user has control.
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
    dynamic data;
    try {
      data = jsonDecode(body);
    } on FormatException {
      if (resp.statusCode >= 400) {
        throw ApiException(
          'Server error (${resp.statusCode}).',
          statusCode: resp.statusCode,
        );
      }
      throw ApiException('The server sent an unreadable reply.');
    }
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
    final data = await _post('/memory', {'key': key, 'value': value})
        as Map<String, dynamic>;
    return ((data['memories'] as List?) ?? [])
        .map((m) => MemoryFact.fromJson(m as Map<String, dynamic>))
        .toList();
  }

  /// Forget one fact; returns the refreshed list.
  Future<List<MemoryFact>> deleteMemory(String key) async {
    final data = await _delete('/memory/${Uri.encodeComponent(key)}')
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
    final data = await _post(
      '/settings/test-provider',
      {'provider': provider},
    ) as Map<String, dynamic>;
    return (
      (data['ok'] as bool?) ?? false,
      (data['message'] as String?) ?? 'Test finished.',
    );
  }

  /// Start a task in a side chat. Returns (taskId, conversationId) —
  /// the server resolves/creates the chat and echoes its id back.
  Future<(String, int?)> startChat(String message, {int? conversationId}) async {
    final data = await _post('/chat', {
      'message': message,
      'conversation_id': conversationId,
    });
    final map = data as Map<String, dynamic>;
    final taskId = map['task_id'] as String?;
    if (taskId == null || taskId.isEmpty) {
      throw ApiException("Couldn't start the task.");
    }
    return (taskId, (map['conversation_id'] as num?)?.toInt());
  }

  /// All side chats, most recently active first — pinned chats on
  /// top (the server orders them that way too; sorted here as well so
  /// an older server that ignores pinning still shows pinned first).
  Future<List<Conversation>> getConversations() async {
    final data = await _get('/conversations') as Map<String, dynamic>;
    final convs = ((data['conversations'] as List?) ?? [])
        .map((c) => Conversation.fromJson(c as Map<String, dynamic>))
        .toList();
    final order = <Conversation, int>{
      for (var i = 0; i < convs.length; i++) convs[i]: i,
    };
    convs.sort((a, b) {
      if (a.pinned != b.pinned) return a.pinned ? -1 : 1;
      return order[a]!.compareTo(order[b]!);
    });
    return convs;
  }

  /// Pin (or unpin) a side chat. Returns the server's pinned state.
  /// Throws ApiException (e.g. 404) on an older server without this
  /// endpoint — the caller shows a snackbar instead of crashing.
  Future<bool> pinConversation(int id, bool pinned) async {
    final data = await _post('/conversations/$id/pin', {'pinned': pinned})
        as Map<String, dynamic>;
    return (data['pinned'] as bool?) ?? pinned;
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

  /// Resume a stopped task from where it stopped (POST
  /// /tasks/{id}/resume). Throws ApiException when the task can't
  /// be resumed (not stopped, or unknown id).
  Future<Map<String, dynamic>> resumeTask(String taskId) async {
    final data = await _post('/tasks/$taskId/resume');
    return Map<String, dynamic>.from(data as Map);
  }

  /// Finished tasks from the saved log (GET /tasks/history) — the
  /// durable history for the Tasks tab's "Past tasks" section.
  /// Throws ApiException on an older server without this endpoint.
  Future<List<TaskHistoryEntry>> getTaskHistory({int limit = 50}) async {
    final data = await _get('/tasks/history?limit=$limit')
        as Map<String, dynamic>;
    return ((data['tasks'] as List?) ?? [])
        .map((t) => TaskHistoryEntry.fromJson(t as Map<String, dynamic>))
        .toList();
  }

  /// Saved browser pages, newest first.
  Future<List<Bookmark>> getBookmarks() async {
    final data = await _get('/browser/bookmarks') as Map<String, dynamic>;
    return ((data['bookmarks'] as List?) ?? [])
        .map((b) => Bookmark.fromJson(b as Map<String, dynamic>))
        .toList();
  }

  /// Save the current page as a bookmark (same URL twice just
  /// updates the title — no duplicates). Returns the saved row.
  Future<Bookmark> saveBookmark(String url, String title) async {
    final data = await _post('/browser/bookmarks', {
      'url': url,
      'title': title,
    });
    return Bookmark.fromJson(data as Map<String, dynamic>);
  }

  /// Remove one saved bookmark.
  Future<void> deleteBookmark(int id) async {
    await _delete('/browser/bookmarks/$id');
  }

  /// Reopen a bookmarked page in the agent browser — it shows live
  /// in the chat panel, like a page the agent opened itself.
  /// Returns the fresh panel state, or null on any failure.
  Future<BrowserState?> openBrowserUrl(String url) async {
    try {
      final data = await _post('/browser/open', {'url': url});
      final state = (data as Map<String, dynamic>)['state'];
      if (state is Map<String, dynamic>) return BrowserState.fromJson(state);
      return null;
    } catch (_) {
      return null;
    }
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
