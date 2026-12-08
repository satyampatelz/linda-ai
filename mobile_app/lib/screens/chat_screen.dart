import 'dart:async';
import 'dart:typed_data';

import 'package:flutter/material.dart';

import '../api.dart';
import '../storage.dart';
import '../theme.dart';
import '../voice.dart';

/// Chat tab — mirrors the PWA: messages, live step log, approval card,
/// composer with send + stop + mic. Polls the backend while a task
/// runs so steps show live. (v0.5: the demo suggestion chips were
/// removed — the composer sits clean at the bottom.)
class ChatScreen extends StatefulWidget {
  const ChatScreen({
    required this.api,
    required this.onAuthError,
    this.fontSize = 'medium',
    super.key,
  });

  final ApiClient api;
  final VoidCallback onAuthError;

  /// Chat text size (small / medium / large) from Settings.
  final String fontSize;

  @override
  State<ChatScreen> createState() => _ChatScreenState();
}

class _ChatMsg {
  _ChatMsg({
    required this.role,
    required this.text,
    this.isError = false,
    this.isWorking = false,
  });

  final String role; // user | agent
  String text;
  final bool isError;
  bool isWorking;
  String? stepLine;

  /// The reply text still streaming in (shown in the working bubble
  /// as it is generated; replaced by the final text on finish).
  String? partialText;
}

class _ChatScreenState extends State<ChatScreen> {
  static _ChatMsg _welcome() => _ChatMsg(
        role: 'agent',
        text:
            'Hey! I\'m Linda — your personal AI agent.\n\n'
            'Just tell me what you need, and I\'ll get it done.',
      );

  final List<_ChatMsg> _messages = [_welcome()];
  final TextEditingController _input = TextEditingController();
  final ScrollController _scroll = ScrollController();

  String? _taskId;
  Timer? _pollTimer;
  List<TaskStep> _steps = [];
  final ValueNotifier<List<TaskStep>> _stepsNotifier = ValueNotifier([]);
  PendingApproval? _pendingApproval;
  bool _sending = false;
  bool _pollInFlight = false;

  // Side chats: the conversation currently open + all conversations
  // (most recently active first), mirroring the PWA's Chats list.
  int? _conversationId;
  List<Conversation> _conversations = [];
  final ValueNotifier<List<Conversation>> _conversationsNotifier =
      ValueNotifier([]);

  // Editing an earlier message: the history index being replaced
  // (null when composing a fresh message).
  int? _editingHistoryIndex;

  // Composer draft: saved per open chat (debounced) as the user types.
  Timer? _draftTimer;
  bool _suppressDraftSave = false;
  int _historyLoadSeq = 0;

  // Secure credential box (v0.7): pending token/ID requests, shown as
  // masked input cards in the chat. Dismissed ones stay hidden for
  // this session.
  List<MessagingPending> _pendingCredentials = [];
  final Set<String> _dismissedPending = {};

  // Voice: mic input + spoken replies (fully on-device, free).
  final VoiceService _voice = VoiceService();
  bool _listening = false;
  bool _listenStarting = false;
  bool _listenStopRequested = false;
  int _speakingIndex = -1;
  String _listenBaseText = '';
  Timer? _listenWatchdog;

  // In-chat search: the find bar searches the open chat's bubbles.
  // Matches are (message index, start offset) pairs; the current one
  // is highlighted stronger and scrolled into view via per-message
  // keys. New messages re-run the search so matches stay live.
  bool _findOpen = false;
  final TextEditingController _findCtrl = TextEditingController();
  final Map<int, GlobalKey> _msgKeys = {};
  List<({int msg, int start})> _findMatches = [];
  int _findCurrent = -1;

  @override
  void initState() {
    super.initState();
    _input.addListener(_onInputChanged);
    _initConversations();
    _checkMessagingPending();
  }

  /// Open the most recently active side chat (created server-side on
  /// first run) and restore its transcript below the welcome bubble,
  /// so reopening the app shows the same chat. Failures are silent —
  /// the chat just starts fresh with the welcome.
  Future<void> _initConversations() async {
    await _loadConversations();
    if (!mounted) return;
    if (_conversations.isNotEmpty) {
      await _openConversation(_conversations.first.id, silent: true);
    } else {
      await _loadChatHistory(null);
      await _loadConversations();
    }
  }

  Future<void> _loadConversations() async {
    try {
      final convs = await widget.api.getConversations();
      if (mounted) {
        setState(() => _conversations = convs);
        _conversationsNotifier.value = convs;
      }
    } catch (_) {
      // server down — keep the list we have
    }
  }

  /// Restore one side chat's saved transcript (v0.9) below the welcome
  /// bubble. With no id, the server resolves (or creates) the chat.
  Future<void> _loadChatHistory(int? conversationId) async {
    final seq = ++_historyLoadSeq;
    (List<ChatHistoryMessage>, int?) result;
    try {
      result = await widget.api.getChatHistory(
        conversationId: conversationId,
      );
    } catch (_) {
      return; // server down — try again next time the app opens
    }
    if (!mounted || seq != _historyLoadSeq) return;
    final (history, resolvedId) = result;
    setState(() {
      if (resolvedId != null) _conversationId = resolvedId;
      _messages
        ..clear()
        ..add(_welcome());
      for (final m in history) {
        if (m.role != 'user' && m.role != 'agent') continue;
        _messages.add(
          _ChatMsg(
            role: m.role,
            text: m.text,
            // Error replies were saved as "Error: ..." — keep the red
            // bubble, like the PWA does.
            isError: m.role == 'agent' && m.text.startsWith('Error: '),
          ),
        );
      }
    });
    _scrollToBottom();
    // Restore this chat's unsent draft, if the composer is empty.
    final draft = await DraftPrefs.loadDraft(resolvedId);
    if (!mounted || seq != _historyLoadSeq) return;
    if (draft != null && _input.text.isEmpty) {
      setState(() => _input.text = draft);
    }
  }

  /// Composer draft auto-save: every keystroke restarts a 400ms
  /// timer; when it fires, the draft is saved for the open chat.
  void _onInputChanged() {
    if (_suppressDraftSave) return;
    _draftTimer?.cancel();
    final conversationId = _conversationId;
    final text = _input.text;
    _draftTimer = Timer(const Duration(milliseconds: 400), () {
      unawaited(DraftPrefs.saveDraft(conversationId, text));
    });
  }

  void _saveDraftNow() {
    unawaited(DraftPrefs.saveDraft(_conversationId, _input.text));
  }

  /// Save the current composer text right now (used when leaving a
  /// chat before the debounce timer fires).
  void _flushDraft() {
    _draftTimer?.cancel();
    _draftTimer = null;
    _saveDraftNow();
  }

  /// Edit one of my own messages: load its text into the composer.
  /// Sending replaces it (and everything after it) via truncate.
  /// Blocked while a task runs — the reply always lands in the chat
  /// it was sent from.
  void _startEdit(int listIndex) {
    if (_taskId != null) return;
    // _messages[0] is the welcome bubble, not history.
    final historyIndex = listIndex - 1;
    if (historyIndex < 0) return;
    setState(() {
      _editingHistoryIndex = historyIndex;
      _input.text = _messages[listIndex].text;
    });
    _scrollToBottom();
  }

  void _cancelEdit() {
    setState(() {
      _editingHistoryIndex = null;
      _input.clear();
    });
  }

  /// Switch to another side chat. Blocked while a task runs — the
  /// reply always lands in the chat it was sent from.
  Future<void> _openConversation(int id, {bool silent = false}) async {
    if (_taskId != null) {
      if (!silent) {
        _showError('Wait for the current task to finish, or stop it first.');
      }
      return;
    }
    // Keep the old chat's unsent draft, clear the composer for the
    // new chat (its own draft is restored by _loadChatHistory).
    _flushDraft();
    _suppressDraftSave = true;
    _input.clear();
    _suppressDraftSave = false;
    if (mounted) setState(() => _editingHistoryIndex = null);
    _conversationId = id;
    _steps = [];
    _stepsNotifier.value = [];
    _pendingApproval = null;
    await _loadChatHistory(id);
  }

  Future<void> _newConversation() async {
    if (_taskId != null) {
      _showError('Wait for the current task to finish, or stop it first.');
      return;
    }
    try {
      final id = await widget.api.createConversation();
      await _loadConversations();
      await _openConversation(id);
    } catch (e) {
      _handleApiError(e);
    }
  }

  Future<void> _deleteConversation(Conversation c) async {
    if (_taskId != null && c.id == _conversationId) {
      _showError('Wait for the current task to finish, or stop it first.');
      return;
    }
    final ok = await showDialog<bool>(
      context: context,
      builder: (context) => AlertDialog(
        title: const Text('Delete chat?'),
        content: Text(
          'Delete chat "${c.title}"? Its messages will be gone.',
        ),
        actions: [
          TextButton(
            onPressed: () => Navigator.pop(context, false),
            child: const Text('Cancel'),
          ),
          TextButton(
            onPressed: () => Navigator.pop(context, true),
            child: const Text('Delete'),
          ),
        ],
      ),
    );
    if (ok != true || !mounted) return;
    try {
      await widget.api.deleteConversation(c.id);
      await _loadConversations();
      if (c.id == _conversationId) {
        if (_conversations.isNotEmpty) {
          await _openConversation(_conversations.first.id);
        } else {
          await _newConversation();
        }
      }
    } catch (e) {
      _handleApiError(e);
    }
  }

  /// Pin or unpin a side chat — pinned chats stay on top of the list.
  /// An older server without POST /conversations/{id}/pin answers 404:
  /// show a snackbar and leave the list as it is, never crash.
  Future<void> _togglePin(Conversation c) async {
    try {
      await widget.api.pinConversation(c.id, !c.pinned);
      await _loadConversations();
    } catch (_) {
      if (!mounted) return;
      ScaffoldMessenger.of(context).showSnackBar(
        const SnackBar(
          content: Text(
            "Pinning needs a newer server — this server doesn't support it yet.",
          ),
          backgroundColor: LindaTheme.amber,
        ),
      );
    }
  }

  String _formatChatDate(String iso) {
    final d = DateTime.tryParse(iso)?.toLocal();
    if (d == null) return '';
    const months = [
      'Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun',
      'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec',
    ];
    final hour = d.hour % 12 == 0 ? 12 : d.hour % 12;
    final ampm = d.hour < 12 ? 'AM' : 'PM';
    final minute = d.minute.toString().padLeft(2, '0');
    return '${d.day} ${months[d.month - 1]}, $hour:$minute $ampm';
  }

  /// Ask the server if a messaging setup is waiting for credentials
  /// (the user enabled a platform in chat and its token/ID is missing).
  Future<void> _checkMessagingPending() async {
    List<MessagingPending> pending;
    try {
      pending = await widget.api.getMessagingPending();
    } catch (_) {
      return; // server down — try again after the next task
    }
    if (!mounted) return;
    setState(() {
      _pendingCredentials = pending
          .where((p) => !_dismissedPending.contains(p.key))
          .toList();
    });
  }

  void _dismissPending(MessagingPending pending) {
    setState(() {
      _dismissedPending.add(pending.key);
      _pendingCredentials.removeWhere((p) => p.key == pending.key);
    });
  }

  @override
  void dispose() {
    _pollTimer?.cancel();
    _listenWatchdog?.cancel();
    _flushDraft();
    _stepsNotifier.dispose();
    _conversationsNotifier.dispose();
    unawaited(_voice.dispose());
    _input.dispose();
    _findCtrl.dispose();
    _scroll.dispose();
    super.dispose();
  }

  // ---- In-chat search ----
  void _runFind() {
    final query = _findCtrl.text.trim();
    final matches = <({int msg, int start})>[];
    if (query.isNotEmpty) {
      final q = query.toLowerCase();
      for (var i = 0; i < _messages.length; i++) {
        final text = _messages[i].text.toLowerCase();
        var idx = text.indexOf(q);
        while (idx != -1) {
          matches.add((msg: i, start: idx));
          idx = text.indexOf(q, idx + q.length);
        }
      }
    }
    setState(() {
      _findMatches = matches;
      _findCurrent = matches.isEmpty ? -1 : 0;
    });
    _scrollToFindCurrent();
  }

  void _stepFind(int dir) {
    if (_findMatches.isEmpty) return;
    setState(() {
      _findCurrent =
          (_findCurrent + dir + _findMatches.length) % _findMatches.length;
    });
    _scrollToFindCurrent();
  }

  void _scrollToFindCurrent() {
    if (_findCurrent < 0 || _findCurrent >= _findMatches.length) return;
    final msgIndex = _findMatches[_findCurrent].msg;
    WidgetsBinding.instance.addPostFrameCallback((_) {
      final ctx = _msgKeys[msgIndex]?.currentContext;
      if (ctx != null && mounted) {
        Scrollable.ensureVisible(
          ctx,
          duration: const Duration(milliseconds: 300),
          alignment: 0.3,
        );
      }
    });
  }

  void _openFind() {
    setState(() => _findOpen = true);
    if (_findCtrl.text.trim().isNotEmpty) _runFind();
  }

  void _closeFind() {
    setState(() {
      _findOpen = false;
      _findMatches = [];
      _findCurrent = -1;
    });
    _findCtrl.clear();
  }

  String get _findCountText {
    if (_findCtrl.text.trim().isEmpty) return '';
    if (_findMatches.isEmpty) return 'No matches';
    return '${_findCurrent + 1} of ${_findMatches.length}';
  }

  void _scrollToBottom() {
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (_scroll.hasClients) {
        _scroll.animateTo(
          _scroll.position.maxScrollExtent,
          duration: const Duration(milliseconds: 250),
          curve: Curves.easeOut,
        );
      }
    });
  }

  void _showError(String message) {
    if (!mounted) return;
    ScaffoldMessenger.of(context).showSnackBar(
      SnackBar(content: Text(message), backgroundColor: LindaTheme.danger),
    );
  }

  void _handleApiError(Object e) {
    if (e is ApiException && e.isAuthError) {
      widget.onAuthError();
    } else {
      _showError(e.toString());
    }
  }

  Future<void> _send() async {
    final text = _input.text.trim();
    if (text.isEmpty || _taskId != null || _sending) return;
    setState(() => _sending = true);
    // Editing an earlier message: first cut the transcript back to
    // just before it, so the edited text takes its place. If the
    // server can't truncate (older version), stop here — do not resend.
    if (_editingHistoryIndex != null) {
      final keep = _editingHistoryIndex!;
      final convId = _conversationId;
      if (convId == null) {
        if (mounted) setState(() => _sending = false);
        _showError("Couldn't edit — reopen the chat and try again.");
        return;
      }
      try {
        await widget.api.truncateConversation(convId, keep);
      } catch (_) {
        if (!mounted) return;
        setState(() => _sending = false);
        _showError(
          "Couldn't edit this message — this server doesn't support editing yet.",
        );
        return;
      }
      if (!mounted) return;
      setState(() {
        _messages.removeRange(keep + 1, _messages.length);
        _editingHistoryIndex = null;
      });
    }
    await _voice.stopSpeaking(); // a new message silences the old reply
    if (mounted) setState(() => _speakingIndex = -1);
    _input.clear();
    unawaited(DraftPrefs.clearDraft(_conversationId));
    setState(() {
      _messages.add(_ChatMsg(role: 'user', text: text));
      _messages.add(
        _ChatMsg(role: 'agent', text: 'Working…', isWorking: true),
      );
      _steps = [];
      _stepsNotifier.value = [];
      _pendingApproval = null;
      _sending = true;
    });
    _scrollToBottom();
    try {
      final (taskId, conversationId) = await widget.api.startChat(
        text,
        conversationId: _conversationId,
      );
      if (!mounted) return;
      if (conversationId != null) _conversationId = conversationId;
      _taskId = taskId;
      setState(() => _sending = false);
      _startPolling();
    } catch (e) {
      if (!mounted) return;
      setState(() {
        _sending = false;
        _messages[_messages.length - 1] = _ChatMsg(
          role: 'agent',
          text: 'Error: ${e.toString()}',
          isError: true,
        );
      });
      _handleApiError(e);
    }
  }

  void _startPolling() {
    _pollTimer?.cancel();
    _pollTimer = Timer.periodic(const Duration(milliseconds: 900), (_) {
      _pollOnce();
    });
    _pollOnce();
  }

  Future<void> _pollOnce() async {
    final taskId = _taskId;
    if (taskId == null || _pollInFlight) return;
    _pollInFlight = true;
    LindaTask task;
    try {
      task = await widget.api.getTask(taskId);
    } on ApiException catch (e) {
      _pollInFlight = false;
      if (!mounted || _taskId != taskId) return;
      if (e.statusCode == 404 || e.statusCode == 401) {
        _finishTask(LindaTask(
          id: taskId,
          message: '',
          status: 'error',
          steps: const [],
          result: null,
          createdAt: '',
          pendingApproval: null,
          error: e.statusCode == 404
              ? 'This task is no longer on the server (it may have restarted). Send the message again.'
              : 'The server rejected the API token. Check it in Settings.',
        ));
      }
      return; // other failures are transient — keep polling
    } catch (_) {
      _pollInFlight = false;
      return; // transient hiccup — keep polling
    }
    _pollInFlight = false;
    if (!mounted || _taskId != taskId) return;
    setState(() {
      _steps = task.steps;
      _stepsNotifier.value = task.steps;
      _pendingApproval = task.pendingApproval;
      final bubble = _messages.lastWhere(
        (m) => m.role == 'agent' && m.isWorking,
        orElse: () => _messages.last,
      );
      if (bubble.isWorking) {
        // Streaming: an "answer" partial fills the bubble as the
        // reply is generated; a "thought" partial is the plan line.
        if (task.partialKind == 'answer' &&
            (task.partialText ?? '').isNotEmpty) {
          bubble.partialText = task.partialText;
        } else if (task.partialKind == 'thought' &&
            (task.partialText ?? '').isNotEmpty) {
          bubble.stepLine = task.partialText;
        } else if (task.steps.isNotEmpty) {
          final last = task.steps.last;
          bubble.stepLine = 'Step ${last.n}: ${last.action}';
        }
      }
    });
    if (task.isFinished) {
      _finishTask(task);
    }
  }

  void _finishTask(LindaTask task) {
    _pollTimer?.cancel();
    _pollTimer = null;
    _taskId = null;
    _pendingApproval = null;
    final text = task.status == 'done'
        ? (task.result ?? 'Done.')
        : task.status == 'stopped'
        ? (task.result ?? 'Task stopped.')
        : 'Error: ${task.error ?? 'something went wrong.'}';
    setState(() {
      final idx = _messages.lastIndexWhere(
        (m) => m.role == 'agent' && m.isWorking,
      );
      if (idx >= 0) {
        _messages[idx] = _ChatMsg(
          role: 'agent',
          text: text,
          isError: task.status == 'error',
        );
      }
    });
    _scrollToBottom();
    if (task.status == 'done') unawaited(_maybeAutoSpeak());
    // If this task asked for messaging credentials, show the secure box.
    unawaited(_checkMessagingPending());
    // The chat's title/order may have changed — refresh the list.
    unawaited(_loadConversations());
  }

  /// Auto-speak (Settings, default OFF): read a finished reply aloud.
  Future<void> _maybeAutoSpeak() async {
    final autoSpeak = await VoicePrefs.loadAutoSpeak();
    if (!mounted || !autoSpeak) return;
    final idx = _messages.lastIndexWhere(
      (m) => m.role == 'agent' && !m.isWorking,
    );
    if (idx >= 0) await _speakMessage(idx);
  }

  Future<void> _stop() async {
    final taskId = _taskId;
    await _voice.stopSpeaking(); // a running reply stops talking too
    if (mounted) setState(() => _speakingIndex = -1);
    if (taskId == null) return;
    try {
      await widget.api.stopTask(taskId);
      if (!mounted) return;
      ScaffoldMessenger.of(
        context,
      ).showSnackBar(const SnackBar(content: Text('Stopping the task…')));
    } catch (e) {
      _handleApiError(e);
    }
  }

  // ---- Voice: mic input + spoken replies ----

  /// Mic button: tap to talk, tap again (or just pause) to stop. The
  /// transcript lands in the composer for editing — never auto-sent.
  Future<void> _toggleMic() async {
    if (_listening) {
      if (_listenStarting) _listenStopRequested = true;
      await _voice.stopListening();
      return; // the watchdog clears the listening UI
    }
    _listenBaseText = _input.text.trim();
    _listenStarting = true;
    _listenStopRequested = false;
    setState(() => _listening = true);
    await _voice.startListening(
      onTranscript: (text, isFinal) {
        if (!mounted || text.isEmpty) return;
        setState(() {
          _input.text = _listenBaseText.isEmpty
              ? text
              : '$_listenBaseText $text';
        });
      },
      onError: (message) {
        if (!mounted) return;
        _showError(message);
      },
    );
    _listenStarting = false;
    if (_listenStopRequested) {
      _listenStopRequested = false;
      await _voice.stopListening();
    }
    if (!mounted) return;
    if (!_voice.isListening) {
      setState(() => _listening = false);
      return;
    }
    // Start the watchdog only once the recognizer is actually live;
    // starting it during async init cleared the UI while mic was on.
    _startListenWatchdog();
  }

  /// The recognizer stops on its own when the user pauses; poll its
  /// state so the listening UI always matches reality.
  void _startListenWatchdog() {
    _listenWatchdog?.cancel();
    _listenWatchdog = Timer.periodic(const Duration(milliseconds: 300), (_) {
      if (!_voice.isListening) {
        _listenWatchdog?.cancel();
        _listenWatchdog = null;
        if (mounted && _listening) setState(() => _listening = false);
      }
    });
  }

  /// Speaker icon on an agent message: tap to hear it, tap again to stop.
  Future<void> _speakMessage(int index) async {
    if (_speakingIndex == index) {
      await _voice.stopSpeaking();
      if (mounted) setState(() => _speakingIndex = -1);
      return;
    }
    setState(() => _speakingIndex = index);
    await _voice.speak(
      _messages[index].text,
      onDone: () {
        // Only clear if this message is still the one speaking (the
        // user may have tapped another message meanwhile).
        if (mounted && _speakingIndex == index) {
          setState(() => _speakingIndex = -1);
        }
      },
    );
  }

  Future<void> _decideApproval(bool approve) async {
    final taskId = _taskId;
    if (taskId == null) return;
    setState(() => _pendingApproval = null);
    try {
      await widget.api.approveTask(taskId, approve);
    } catch (e) {
      _handleApiError(e);
    }
  }

  void _openStepsSheet() {
    showModalBottomSheet<void>(
      context: context,
      isScrollControlled: true,
      backgroundColor: Colors.transparent,
      builder: (context) {
        return DraggableScrollableSheet(
          initialChildSize: 0.7,
          minChildSize: 0.4,
          maxChildSize: 0.9,
          builder: (context, scrollController) {
            return Container(
              decoration: BoxDecoration(
                color: LindaTheme.sheetFor(context),
                borderRadius: BorderRadius.vertical(top: Radius.circular(18)),
              ),
              child: Column(
                children: [
                  Padding(
                    padding: const EdgeInsets.all(16),
                    child: Row(
                      mainAxisAlignment: MainAxisAlignment.spaceBetween,
                      children: [
                        const Text(
                          'Live steps',
                          style: TextStyle(
                            fontSize: 16,
                            fontWeight: FontWeight.w700,
                          ),
                        ),
                        IconButton(
                          icon: const LindaIcon('close', size: 20),
                          onPressed: () => Navigator.pop(context),
                        ),
                      ],
                    ),
                  ),
                  Expanded(
                    child: ValueListenableBuilder<List<TaskStep>>(
                      valueListenable: _stepsNotifier,
                      builder: (context, steps, _) => steps.isEmpty
                        ? Center(
                            child: Padding(
                              padding: EdgeInsets.all(24),
                              child: Text(
                                'Your agent\'s steps will appear here live.',
                                style: TextStyle(color: LindaTheme.mutedFor(context)),
                                textAlign: TextAlign.center,
                              ),
                            ),
                          )
                        : ListView.builder(
                            controller: scrollController,
                            padding: const EdgeInsets.symmetric(
                              horizontal: 12,
                              vertical: 4,
                            ),
                            itemCount: steps.length,
                            itemBuilder: (context, i) {
                              final s = steps[i];
                              return _StepCard(step: s, api: widget.api);
                            },
                          ),
                    ),
                  ),
                ],
              ),
            );
          },
        );
      },
    );
  }

  /// Chats sheet (side chats): switch, start a new chat, or delete one.
  void _openChatsSheet() {
    unawaited(_loadConversations());
    showModalBottomSheet<void>(
      context: context,
      isScrollControlled: true,
      backgroundColor: Colors.transparent,
      builder: (sheetContext) {
        return StatefulBuilder(
          builder: (sheetContext, setSheetState) {
            return DraggableScrollableSheet(
              initialChildSize: 0.7,
              minChildSize: 0.4,
              maxChildSize: 0.9,
              builder: (context, scrollController) {
                return Container(
                  decoration: BoxDecoration(
                    color: LindaTheme.sheetFor(context),
                    borderRadius: BorderRadius.vertical(
                      top: Radius.circular(18),
                    ),
                  ),
                  child: Column(
                    children: [
                      Padding(
                        padding: const EdgeInsets.all(16),
                        child: Row(
                          mainAxisAlignment: MainAxisAlignment.spaceBetween,
                          children: [
                            const Text(
                              'Chats',
                              style: TextStyle(
                                fontSize: 16,
                                fontWeight: FontWeight.w700,
                              ),
                            ),
                            IconButton(
                              icon: const LindaIcon('close', size: 20),
                              onPressed: () => Navigator.pop(sheetContext),
                            ),
                          ],
                        ),
                      ),
                      Padding(
                        padding: const EdgeInsets.fromLTRB(16, 0, 16, 8),
                        child: SizedBox(
                          width: double.infinity,
                          child: FilledButton.icon(
                            onPressed: () async {
                              Navigator.pop(sheetContext);
                              await _newConversation();
                            },
                            icon: const LindaIcon(
                              'plus',
                              size: 18,
                              color: Colors.white,
                            ),
                            label: const Text('New chat'),
                          ),
                        ),
                      ),
                      Expanded(
                        child: ValueListenableBuilder<List<Conversation>>(
                          valueListenable: _conversationsNotifier,
                          builder: (context, conversations, _) =>
                              conversations.isEmpty
                            ? Center(
                                child: Padding(
                                  padding: EdgeInsets.all(24),
                                  child: Text(
                                    'No chats yet — start a new one.',
                                    style: TextStyle(
                                      color: LindaTheme.mutedFor(context),
                                    ),
                                    textAlign: TextAlign.center,
                                  ),
                                ),
                              )
                            : ListView.builder(
                                controller: scrollController,
                                padding: const EdgeInsets.symmetric(
                                  horizontal: 12,
                                  vertical: 4,
                                ),
                                itemCount: conversations.length,
                                itemBuilder: (context, i) {
                                  final c = conversations[i];
                                  final active = c.id == _conversationId;
                                  return Card(
                                    margin: const EdgeInsets.only(bottom: 8),
                                    color: active
                                        ? (LindaTheme.isDark(context)
                                            ? const Color(0xFF0A2E22)
                                            : const Color(0xFFDFF3E6))
                                        : null,
                                    child: ListTile(
                                      title: Row(
                                        children: [
                                          if (c.pinned)
                                            const Padding(
                                              padding: EdgeInsets.only(
                                                right: 6,
                                              ),
                                              child: LindaIcon(
                                                'pin',
                                                size: 14,
                                                color: LindaTheme.accent,
                                              ),
                                            ),
                                          Expanded(
                                            child: Text(
                                              c.title,
                                              maxLines: 1,
                                              overflow: TextOverflow.ellipsis,
                                              style: const TextStyle(
                                                fontWeight: FontWeight.w600,
                                              ),
                                            ),
                                          ),
                                        ],
                                      ),
                                      subtitle: Text(
                                        '${_formatChatDate(c.updatedAt)}'
                                        '${c.messageCount > 0 ? ' · ${c.messageCount} messages' : ''}',
                                        style: TextStyle(
                                          color: LindaTheme.mutedFor(context),
                                          fontSize: 12,
                                        ),
                                      ),
                                      trailing: Row(
                                        mainAxisSize: MainAxisSize.min,
                                        children: [
                                          IconButton(
                                            icon: LindaIcon(
                                              'pin',
                                              size: 18,
                                              color: c.pinned
                                                  ? LindaTheme.accent
                                                  : LindaTheme.mutedFor(
                                                      context,
                                                    ),
                                            ),
                                            tooltip: c.pinned
                                                ? 'Unpin chat'
                                                : 'Pin chat',
                                            onPressed: () async {
                                              await _togglePin(c);
                                              if (sheetContext.mounted) {
                                                setSheetState(() {});
                                              }
                                            },
                                          ),
                                          IconButton(
                                            icon: const LindaIcon(
                                              'trash',
                                              size: 18,
                                            ),
                                            tooltip: 'Delete chat',
                                            onPressed: () async {
                                              await _deleteConversation(c);
                                              if (sheetContext.mounted) {
                                                setSheetState(() {});
                                              }
                                            },
                                          ),
                                        ],
                                      ),
                                      onTap: () async {
                                        Navigator.pop(sheetContext);
                                        await _openConversation(c.id);
                                      },
                                    ),
                                  );
                                },
                              ),
                        ),
                      ),
                    ],
                  ),
                );
              },
            );
          },
        );
      },
    );
  }

  @override
  Widget build(BuildContext context) {
    final running = _taskId != null;
    return Column(
      children: [
        Padding(
          padding: const EdgeInsets.fromLTRB(12, 8, 12, 0),
          child: Row(
            children: [
              ActionChip(
                avatar: const LindaIcon('chat', size: 18),
                label: const Text('Chats'),
                onPressed: _openChatsSheet,
                backgroundColor: LindaTheme.glassStrongFor(context),
              ),
              const SizedBox(width: 8),
              ActionChip(
                avatar: const LindaIcon('plus', size: 18),
                label: const Text('New chat'),
                onPressed: () => unawaited(_newConversation()),
                backgroundColor: LindaTheme.glassStrongFor(context),
              ),
              const SizedBox(width: 8),
              ActionChip(
                avatar: const LindaIcon('search', size: 18),
                label: const Text('Search'),
                onPressed: _openFind,
                backgroundColor: LindaTheme.glassStrongFor(context),
              ),
            ],
          ),
        ),
        if (_findOpen)
          Padding(
            padding: const EdgeInsets.fromLTRB(12, 8, 12, 0),
            child: Container(
              padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 4),
              decoration: BoxDecoration(
                color: LindaTheme.glassStrongFor(context),
                borderRadius: BorderRadius.circular(14),
                border: Border.all(
                  color: LindaTheme.borderFor(context),
                  width: 0.75,
                ),
              ),
              child: Row(
                children: [
                  Expanded(
                    child: TextField(
                      controller: _findCtrl,
                      autofocus: true,
                      decoration: const InputDecoration(
                        hintText: 'Search in this chat…',
                        border: InputBorder.none,
                        isDense: true,
                      ),
                      onChanged: (_) => _runFind(),
                      onSubmitted: (_) => _stepFind(1),
                    ),
                  ),
                  Text(
                    _findCountText,
                    style: TextStyle(
                      fontSize: 12,
                      color: LindaTheme.mutedFor(context),
                    ),
                  ),
                  IconButton(
                    icon: const LindaIcon('chevron_up', size: 20),
                    tooltip: 'Previous match',
                    onPressed: () => _stepFind(-1),
                  ),
                  IconButton(
                    icon: const LindaIcon('chevron_down', size: 20),
                    tooltip: 'Next match',
                    onPressed: () => _stepFind(1),
                  ),
                  IconButton(
                    icon: const LindaIcon('close', size: 16),
                    tooltip: 'Close search',
                    onPressed: _closeFind,
                  ),
                ],
              ),
            ),
          ),
        Expanded(
          child: ListView.builder(
            controller: _scroll,
            padding: const EdgeInsets.fromLTRB(12, 12, 12, 8),
            itemCount: _messages.length,
            itemBuilder: (context, i) {
              final m = _messages[i];
              // The current find match inside this bubble (its start
              // offset), or null when the current match is elsewhere.
              int? currentStart;
              if (_findOpen && _findCurrent >= 0 &&
                  _findCurrent < _findMatches.length &&
                  _findMatches[_findCurrent].msg == i) {
                currentStart = _findMatches[_findCurrent].start;
              }
              return Container(
                key: _msgKeys.putIfAbsent(i, () => GlobalKey()),
                child: _MessageBubble(
                  msg: m,
                  speaking: _speakingIndex == i,
                  onSpeak: () => _speakMessage(i),
                  fontSize: widget.fontSize,
                  findQuery: _findOpen ? _findCtrl.text.trim() : '',
                  currentMatchStart: currentStart,
                  // My own saved messages (not the welcome bubble) get an
                  // edit action while no task is running.
                  onEdit: m.role == 'user' && _taskId == null && i > 0
                      ? () => _startEdit(i)
                      : null,
                ),
              );
            },
          ),
        ),
        if (_pendingApproval != null)
          _ApprovalCard(approval: _pendingApproval!, onDecide: _decideApproval),
        for (final p in _pendingCredentials)
          _SecureCredentialCard(
            key: ValueKey('credential-${p.platform}'),
            api: widget.api,
            pending: p,
            onSaved: _checkMessagingPending,
            onDismiss: () => _dismissPending(p),
          ),
        _BrowserPanel(api: widget.api),
        if (_steps.isNotEmpty || running)
          Padding(
            padding: const EdgeInsets.fromLTRB(12, 0, 12, 6),
            child: Align(
              alignment: Alignment.centerLeft,
              child: ActionChip(
                avatar: const LindaIcon('list', size: 18),
                label: Text(
                  'Live steps (${_steps.length}) — tap to view',
                ),
                onPressed: _openStepsSheet,
                backgroundColor: LindaTheme.glassStrongFor(context),
              ),
            ),
          ),
        if (_listening)
          Padding(
            padding: const EdgeInsets.fromLTRB(12, 4, 12, 6),
            child: Container(
              padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 7),
              decoration: BoxDecoration(
                color: LindaTheme.glassStrongFor(context),
                borderRadius: BorderRadius.circular(999),
                border: Border.all(
                  color: LindaTheme.borderFor(context),
                  width: 0.75,
                ),
              ),
              child: const Row(
                mainAxisSize: MainAxisSize.min,
                mainAxisAlignment: MainAxisAlignment.center,
                children: [
                  LindaIcon('mic', size: 16),
                  SizedBox(width: 7),
                  Flexible(
                    child: Text(
                      'Listening… speak — tap the mic again to stop',
                      style: TextStyle(fontSize: 13),
                      textAlign: TextAlign.center,
                    ),
                  ),
                ],
              ),
            ),
          ),
        if (_editingHistoryIndex != null)
          Padding(
            padding: const EdgeInsets.fromLTRB(12, 0, 12, 6),
            child: Container(
              padding: const EdgeInsets.symmetric(
                horizontal: 12,
                vertical: 7,
              ),
              decoration: BoxDecoration(
                color: LindaTheme.glassStrongFor(context),
                borderRadius: BorderRadius.circular(999),
                border: Border.all(
                  color: LindaTheme.borderFor(context),
                  width: 0.75,
                ),
              ),
              child: Row(
                children: [
                  const LindaIcon('edit', size: 16),
                  const SizedBox(width: 7),
                  const Expanded(
                    child: Text(
                      'Editing a message — sending replaces it and everything after it',
                      style: TextStyle(fontSize: 13),
                    ),
                  ),
                  InkWell(
                    onTap: _cancelEdit,
                    child: const LindaIcon('close', size: 18),
                  ),
                ],
              ),
            ),
          ),
        _Composer(
          controller: _input,
          running: running,
          sending: _sending,
          listening: _listening,
          onSend: _send,
          onStop: _stop,
          onMic: _toggleMic,
        ),
      ],
    );
  }
}

class _MessageBubble extends StatelessWidget {
  const _MessageBubble({
    required this.msg,
    required this.onSpeak,
    required this.speaking,
    this.onEdit,
    this.fontSize = 'medium',
    this.findQuery = '',
    this.currentMatchStart,
  });

  final _ChatMsg msg;
  final VoidCallback onSpeak;
  final bool speaking;
  final VoidCallback? onEdit;

  /// Chat text size from Settings (small / medium / large).
  final String fontSize;

  /// In-chat search: the query to highlight ("" = no search) and the
  /// start offset of the current match inside this bubble, if any.
  final String findQuery;
  final int? currentMatchStart;

  /// Message text as spans: plain when not searching, amber
  /// highlights on every match and orange on the current one.
  List<TextSpan> _highlightSpans(String text, TextStyle base) {
    if (findQuery.isEmpty) {
      return [TextSpan(text: text, style: base)];
    }
    final lower = text.toLowerCase();
    final q = findQuery.toLowerCase();
    final spans = <TextSpan>[];
    var pos = 0;
    var idx = lower.indexOf(q);
    while (idx != -1) {
      if (idx > pos) {
        spans.add(TextSpan(text: text.substring(pos, idx), style: base));
      }
      final isCurrent = currentMatchStart != null && idx == currentMatchStart;
      spans.add(TextSpan(
        text: text.substring(idx, idx + q.length),
        style: base.copyWith(
          backgroundColor: isCurrent
              ? const Color(0xFFF59E0B)
              : const Color(0x73FBBF24),
          color: isCurrent ? Colors.white : base.color,
        ),
      ));
      pos = idx + q.length;
      idx = lower.indexOf(q, pos);
    }
    if (pos < text.length) {
      spans.add(TextSpan(text: text.substring(pos), style: base));
    }
    return spans;
  }

  @override
  Widget build(BuildContext context) {
    final isUser = msg.role == 'user';
    return Align(
      alignment: isUser ? Alignment.centerRight : Alignment.centerLeft,
      child: Row(
        mainAxisSize: MainAxisSize.min,
        crossAxisAlignment: CrossAxisAlignment.end,
        children: [
          Flexible(
            child: Padding(
              padding: const EdgeInsets.only(bottom: 10),
              child: Stack(
                clipBehavior: Clip.none,
                children: [
                  Container(
                    constraints: BoxConstraints(
                      maxWidth: MediaQuery.of(context).size.width * 0.86,
                    ),
                    padding: const EdgeInsets.symmetric(
                      horizontal: 13,
                      vertical: 10,
                    ),
                    decoration: BoxDecoration(
                      gradient: isUser
                          ? LindaTheme.userBubbleGradientFor(context)
                          : LindaTheme.agentBubbleGradientFor(context),
                      borderRadius: BorderRadius.only(
                        topLeft: const Radius.circular(18),
                        topRight: const Radius.circular(18),
                        bottomLeft: Radius.circular(isUser ? 18 : 5),
                        bottomRight: Radius.circular(isUser ? 5 : 18),
                      ),
                      border: Border.all(
                        color: LindaTheme.borderFor(context),
                        width: 0.75,
                      ),
                      boxShadow: const [
                        BoxShadow(
                          color: Color(0x14064E3B),
                          blurRadius: 2,
                          offset: Offset(0, 1),
                        ),
                        BoxShadow(
                          color: Color(0x26064E3B),
                          blurRadius: 20,
                          offset: Offset(0, 6),
                        ),
                      ],
                    ),
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: [
                        if (msg.isWorking &&
                            (msg.partialText ?? '').isNotEmpty)
                          // The reply is streaming in — show it as it
                          // is generated, with a small spinner below.
                          Column(
                            crossAxisAlignment: CrossAxisAlignment.start,
                            children: [
                              Text(
                                msg.partialText!,
                                style: TextStyle(
                                  fontSize:
                                      LindaTheme.chatFontSize(fontSize),
                                  color: LindaTheme.textFor(context),
                                ),
                              ),
                              const SizedBox(height: 6),
                              const SizedBox(
                                width: 12,
                                height: 12,
                                child: CircularProgressIndicator(
                                  strokeWidth: 2,
                                ),
                              ),
                            ],
                          )
                        else if (msg.isWorking)
                          const Row(
                            mainAxisSize: MainAxisSize.min,
                            children: [
                              SizedBox(
                                width: 14,
                                height: 14,
                                child: CircularProgressIndicator(
                                  strokeWidth: 2,
                                ),
                              ),
                              SizedBox(width: 8),
                              Flexible(child: Text('Working…')),
                            ],
                          )
                        else
                          RichText(
                            text: TextSpan(
                              children: _highlightSpans(
                                msg.text,
                                TextStyle(
                                  fontSize:
                                      LindaTheme.chatFontSize(fontSize),
                                  color: isUser
                                      ? LindaTheme.textFor(context)
                                      : (msg.isError
                                          ? LindaTheme.danger
                                          : LindaTheme.textFor(context)),
                                ),
                              ),
                            ),
                          ),
                        if (msg.isWorking && msg.stepLine != null) ...[
                          const SizedBox(height: 4),
                          Text(
                            msg.stepLine!,
                            style: TextStyle(
                              color: LindaTheme.mutedFor(context),
                              fontSize: 13,
                            ),
                          ),
                        ],
                      ],
                    ),
                  ),
                  // Speaker badge on finished agent messages (tap to hear
                  // it) — overlaps the bubble's bottom-right corner so it
                  // reads as part of the message, not a floating circle.
                  if (!isUser && !msg.isWorking)
                    Positioned(
                      right: -8,
                      bottom: 2,
                      child: Container(
                        width: 30,
                        height: 30,
                        decoration: BoxDecoration(
                          gradient: speaking
                              ? LindaTheme.accentGradient
                              : null,
                          color: speaking
                              ? null
                              : LindaTheme.glassStrongFor(context),
                          shape: BoxShape.circle,
                          border: Border.all(
                            color: LindaTheme.borderFor(context),
                            width: 0.75,
                          ),
                          boxShadow: const [
                            BoxShadow(
                              color: Color(0x33064E3B),
                              blurRadius: 12,
                              offset: Offset(0, 4),
                            ),
                          ],
                        ),
                        child: InkWell(
                          onTap: onSpeak,
                          customBorder: const CircleBorder(),
                          child: Center(
                            child: speaking
                                ? const LindaIcon(
                                    'speaker',
                                    size: 17,
                                    color: Colors.white,
                                  )
                                : const LindaIcon('speaker', size: 17),
                          ),
                        ),
                      ),
                    ),
                  // Edit badge on my own messages — loads the text into
                  // the composer; sending replaces it (and everything
                  // after it) via truncate. Mirrors the speaker badge
                  // on the bubble's bottom-left corner.
                  if (isUser && onEdit != null)
                    Positioned(
                      left: -8,
                      bottom: 2,
                      child: Container(
                        width: 30,
                        height: 30,
                        decoration: BoxDecoration(
                          color: LindaTheme.glassStrongFor(context),
                          shape: BoxShape.circle,
                          border: Border.all(
                            color: LindaTheme.borderFor(context),
                            width: 0.75,
                          ),
                          boxShadow: const [
                            BoxShadow(
                              color: Color(0x33064E3B),
                              blurRadius: 12,
                              offset: Offset(0, 4),
                            ),
                          ],
                        ),
                        child: InkWell(
                          onTap: onEdit,
                          customBorder: const CircleBorder(),
                          child: const Center(
                            child: LindaIcon('edit', size: 16),
                          ),
                        ),
                      ),
                    ),
                ],
              ),
            ),
          ),
        ],
      ),
    );
  }
}

class _ApprovalCard extends StatelessWidget {
  const _ApprovalCard({required this.approval, required this.onDecide});

  final PendingApproval approval;
  final void Function(bool approve) onDecide;

  @override
  Widget build(BuildContext context) {
    return Container(
      margin: const EdgeInsets.fromLTRB(12, 0, 12, 8),
      padding: const EdgeInsets.all(12),
      decoration: BoxDecoration(
        color: LindaTheme.isDark(context)
            ? const Color(0xFF3A2F10)
            : const Color(0xFFFFFBEB),
        border: Border.all(color: const Color(0xFFF59E0B)),
        borderRadius: BorderRadius.circular(18),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          const Text(
            'Approval needed',
            style: TextStyle(fontWeight: FontWeight.w700),
          ),
          const SizedBox(height: 4),
          Text(
            '${approval.action} — ${approval.detail}',
            style: TextStyle(
              color: LindaTheme.mutedFor(context),
              fontSize: 13,
            ),
          ),
          const SizedBox(height: 10),
          Row(
            children: [
              Expanded(
                child: FilledButton(
                  onPressed: () => onDecide(true),
                  style: FilledButton.styleFrom(
                    backgroundColor: LindaTheme.green,
                  ),
                  child: const Text('Approve'),
                ),
              ),
              const SizedBox(width: 8),
              Expanded(
                child: FilledButton(
                  onPressed: () => onDecide(false),
                  style: FilledButton.styleFrom(
                    backgroundColor: LindaTheme.danger,
                  ),
                  child: const Text('Reject'),
                ),
              ),
            ],
          ),
        ],
      ),
    );
  }
}

/// Secure credential box (v0.7) — rendered in the chat when the user
/// enables WhatsApp/Instagram auto-reply and a token/ID is missing.
/// Masked password inputs; the token is pasted here once, never as a
/// chat message. Values are never logged or shown back.
class _SecureCredentialCard extends StatefulWidget {
  const _SecureCredentialCard({
    super.key,
    required this.api,
    required this.pending,
    required this.onSaved,
    required this.onDismiss,
  });

  final ApiClient api;
  final MessagingPending pending;
  final VoidCallback onSaved;
  final VoidCallback onDismiss;

  @override
  State<_SecureCredentialCard> createState() => _SecureCredentialCardState();
}

class _SecureCredentialCardState extends State<_SecureCredentialCard> {
  // Field labels + hints: [label, hint]. Same wording as the PWA.
  static const Map<String, Map<String, List<String>>> _meta = {
    'whatsapp': {
      'token': [
        'WhatsApp access token',
        'Meta dashboard → WhatsApp → API Setup → permanent token (create it via a System User).',
      ],
      'target_id': [
        'WhatsApp phone number ID',
        'Find it in Meta dashboard → WhatsApp → API Setup.',
      ],
      'verify_token': [
        'Verify token',
        'Make up any secret string — enter the same string when verifying the webhook in the Meta dashboard.',
      ],
      'app_secret': [
        'App secret (optional)',
        'Meta app → Settings → Basic → App Secret. Used to check webhook signatures.',
      ],
    },
    'instagram': {
      'token': [
        'Instagram access token (Page token)',
        'Access token of the linked Facebook Page.',
      ],
      'target_id': [
        'Facebook Page ID',
        'ID of the Facebook Page linked to Instagram.',
      ],
      'verify_token': [
        'Verify token',
        'Make up any secret string — enter the same string when verifying the webhook in the Meta dashboard.',
      ],
      'app_secret': [
        'App secret (optional)',
        'Meta app → Settings → Basic → App Secret. Used to check webhook signatures.',
      ],
    },
  };
  static const _order = ['token', 'target_id', 'verify_token', 'app_secret'];

  final Map<String, TextEditingController> _controllers = {};
  bool _saving = false;
  String? _error;
  String? _doneMessage;

  @override
  void initState() {
    super.initState();
    for (final field in _orderedFields) {
      _controllers[field] = TextEditingController();
    }
  }

  @override
  void didUpdateWidget(covariant _SecureCredentialCard oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (oldWidget.pending.platform != widget.pending.platform ||
        oldWidget.pending.fields.join(',') != widget.pending.fields.join(',')) {
      _doneMessage = null;
      _error = null;
      for (final field in _orderedFields) {
        _controllers.putIfAbsent(field, TextEditingController.new);
      }
    }
  }

  @override
  void dispose() {
    for (final c in _controllers.values) {
      c.dispose();
    }
    super.dispose();
  }

  List<String> get _orderedFields => _order
      .where((f) => widget.pending.fields.contains(f))
      .toList();

  String get _name =>
      widget.pending.platform == 'whatsapp' ? 'WhatsApp' : 'Instagram';

  Future<void> _save() async {
    final values = <String, String>{};
    for (final entry in _controllers.entries) {
      final v = entry.value.text.trim();
      if (v.isNotEmpty) values[entry.key] = v;
    }
    if (values.isEmpty) {
      setState(() => _error = 'Enter something first — all fields are empty.');
      return;
    }
    setState(() {
      _saving = true;
      _error = null;
    });
    try {
      final result = await widget.api.saveMessagingCredentials(
        widget.pending.platform,
        values,
      );
      if (!mounted) return;
      // Clear the inputs (values must not linger in the widgets).
      for (final c in _controllers.values) {
        c.clear();
      }
      setState(() {
        _saving = false;
        _doneMessage = result.message;
      });
      widget.onSaved(); // anything still missing gets a fresh card
    } catch (e) {
      if (!mounted) return;
      setState(() {
        _saving = false;
        _error = e.toString();
      });
    }
  }

  @override
  Widget build(BuildContext context) {
    final meta = _meta[widget.pending.platform] ?? const {};
    return Container(
      margin: const EdgeInsets.fromLTRB(12, 0, 12, 8),
      padding: const EdgeInsets.all(12),
      decoration: BoxDecoration(
        gradient: LinearGradient(
          begin: Alignment.topLeft,
          end: Alignment.bottomRight,
          colors: LindaTheme.isDark(context)
              ? [Color(0xFF0A2E22), Color(0xFF173D2C), Color(0xFF2A2410)]
              : [Color(0xFFECFDF5), Color(0xFFFFF8E6), Color(0xFFFEF3C7)],
        ),
        border: Border.all(color: LindaTheme.borderFor(context)),
        borderRadius: BorderRadius.circular(18),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Row(
            children: [
              const LindaIcon('lock', size: 18),
              const SizedBox(width: 8),
              Expanded(
                child: Text(
                  '$_name setup — secure box',
                  style: const TextStyle(fontWeight: FontWeight.w700),
                ),
              ),
              IconButton(
                icon: const LindaIcon('close', size: 18),
                onPressed: widget.onDismiss,
                tooltip: 'Close',
              ),
            ],
          ),
          if (_doneMessage != null)
            Text(_doneMessage!)
          else ...[
            Text(
              'Paste the token here — this is not a chat message, and the '
              'token will never be shown (it stays masked). Auto-reply '
              'starts as soon as you save.',
              style: TextStyle(
                color: LindaTheme.mutedFor(context),
                fontSize: 13,
              ),
            ),
            const SizedBox(height: 8),
            for (final field in _orderedFields) ...[
              Text(
                (meta[field]?[0] ?? field),
                style: const TextStyle(
                  fontSize: 13,
                  fontWeight: FontWeight.w600,
                ),
              ),
              const SizedBox(height: 4),
              TextField(
                controller: _controllers[field],
                obscureText: field != 'target_id',
                autocorrect: false,
                decoration: InputDecoration(
                  hintText: field == 'app_secret'
                      ? 'Optional — you can leave it blank'
                      : null,
                ),
              ),
              if ((meta[field]?[1] ?? '').isNotEmpty)
                Padding(
                  padding: const EdgeInsets.only(top: 2, bottom: 8),
                  child: Text(
                    meta[field]![1],
                    style: TextStyle(
                      color: LindaTheme.mutedFor(context),
                      fontSize: 12,
                    ),
                  ),
                ),
            ],
            if (_error != null)
              Padding(
                padding: const EdgeInsets.only(bottom: 8),
                child: Text(
                  _error!,
                  style: const TextStyle(color: LindaTheme.danger),
                ),
              ),
            SizedBox(
              width: double.infinity,
              child: FilledButton(
                onPressed: _saving ? null : _save,
                style: FilledButton.styleFrom(
                  backgroundColor: LindaTheme.green,
                ),
                child: Text(
                  _saving ? 'Saving…' : 'Save — turn on auto-reply',
                ),
              ),
            ),
          ],
        ],
      ),
    );
  }
}

class _Composer extends StatelessWidget {
  const _Composer({
    required this.controller,
    required this.running,
    required this.sending,
    required this.listening,
    required this.onSend,
    required this.onStop,
    required this.onMic,
  });

  final TextEditingController controller;
  final bool running;
  final bool sending;
  final bool listening;
  final VoidCallback onSend;
  final VoidCallback onStop;
  final VoidCallback onMic;

  @override
  Widget build(BuildContext context) {
    return Container(
      padding: EdgeInsets.fromLTRB(
        12,
        10,
        12,
        10 + MediaQuery.of(context).padding.bottom,
      ),
      decoration: BoxDecoration(
        color: LindaTheme.glassFor(context),
        border: Border(
          top: BorderSide(
            color: LindaTheme.borderFor(context),
            width: 0.75,
          ),
        ),
      ),
      child: Row(
        crossAxisAlignment: CrossAxisAlignment.end,
        children: [
          Expanded(
            child: TextField(
              controller: controller,
              minLines: 1,
              maxLines: 4,
              textInputAction: TextInputAction.send,
              onSubmitted: (_) => onSend(),
              decoration: InputDecoration(
                hintText: 'Tell Linda what to do…',
                hintStyle: TextStyle(color: LindaTheme.mutedFor(context)),
                border: OutlineInputBorder(
                  borderRadius: BorderRadius.circular(28),
                ),
                contentPadding: const EdgeInsets.symmetric(
                  horizontal: 16,
                  vertical: 11,
                ),
              ),
            ),
          ),
          const SizedBox(width: 8),
          // Mic button: tap to talk instead of typing. The hero detail —
          // the custom orbit-mic glyph, same size and shape as the send
          // button. While listening it turns red with a white glyph.
          Container(
            decoration: BoxDecoration(
              gradient: listening
                  ? const LinearGradient(
                      begin: Alignment.topLeft,
                      end: Alignment.bottomRight,
                      colors: [Color(0xFFFCA5A5), Color(0xFFF87171)],
                    )
                  : LinearGradient(
                      begin: Alignment.topLeft,
                      end: Alignment.bottomRight,
                      colors: LindaTheme.isDark(context)
                          ? [Color(0xF50A2E22), Color(0xEB06231A)]
                          : [Color(0xF5FFFDF5), Color(0xEBDCF2E4)],
                    ),
              shape: BoxShape.circle,
              border: Border.all(
                color: LindaTheme.borderFor(context),
                width: 0.75,
              ),
              boxShadow: [
                BoxShadow(
                  color: LindaTheme.accent.withValues(alpha: 0.28),
                  blurRadius: 14,
                  offset: const Offset(0, 4),
                ),
                BoxShadow(
                  color: LindaTheme.accent.withValues(alpha: 0.10),
                  blurRadius: 0,
                  spreadRadius: 3,
                ),
              ],
            ),
            child: IconButton(
              onPressed: onMic,
              tooltip: listening ? 'Stop listening' : 'Speak to type',
              icon: listening
                  ? const LindaIcon('mic', size: 26, color: Colors.white)
                  : const LindaIcon('mic', size: 26),
            ),
          ),
          const SizedBox(width: 8),
          if (running)
            FloatingActionButton.small(
              heroTag: 'stop',
              onPressed: onStop,
              backgroundColor: LindaTheme.danger,
              child: const LindaIcon('stop', size: 20, color: Colors.white),
            ),
          if (running) const SizedBox(width: 8),
          Container(
            decoration: BoxDecoration(
              gradient: LindaTheme.accentGradient,
              shape: BoxShape.circle,
              boxShadow: [
                BoxShadow(
                  color: LindaTheme.accent.withValues(alpha: 0.45),
                  blurRadius: 16,
                  offset: const Offset(0, 6),
                ),
                BoxShadow(
                  color: LindaTheme.accent.withValues(alpha: 0.3),
                  blurRadius: 3,
                  offset: const Offset(0, 1),
                ),
              ],
            ),
            child: IconButton(
              onPressed: (running || sending) ? null : onSend,
              icon: const LindaIcon('send', size: 21, color: Colors.white),
            ),
          ),
        ],
      ),
    );
  }
}

/// Screenshot fetches are cached by URL so step cards don't refetch on
/// every rebuild (the steps sheet rebuilds on each poll).
final Map<String, Future<Uint8List?>> _shotFutures = {};

/// In-chat browser panel (v0.11) — mirrors the PWA: the agent's browser
/// lives inside the chat. Three buttons: "Open browser" (full-screen
/// live view), "Stop task" (stop the running task), "Take control"
/// (hands the browser to the user — taps + typing forwarded into the
/// page, agent waits), "Give back to Linda" returns it. Polls
/// /browser/state every second and refreshes the frame ~700ms while
/// open. Coordinates map onto the browser's 1280x800 viewport.
class _BrowserPanel extends StatefulWidget {
  const _BrowserPanel({required this.api});

  final ApiClient api;

  @override
  State<_BrowserPanel> createState() => _BrowserPanelState();
}

class _BrowserPanelState extends State<_BrowserPanel> {
  static const double _viewportW = 1280;
  static const double _viewportH = 800;

  BrowserState? _state;
  Uint8List? _frame;
  Timer? _stateTimer;
  Timer? _frameTimer;
  bool _stopping = false;
  bool _statePollInFlight = false;
  bool _frameFetchInFlight = false;
  final TextEditingController _typeController = TextEditingController();

  // Saved browser pages (GET /browser/bookmarks) — loaded once at
  // startup and after every save/delete/open.
  List<Bookmark> _bookmarks = [];

  bool get _controlled => _state?.userControlled ?? false;
  bool get _open => _state?.open ?? false;

  @override
  void initState() {
    super.initState();
    unawaited(_pollState());
    unawaited(_loadBookmarks());
    _stateTimer = Timer.periodic(
      const Duration(seconds: 1),
      (_) => unawaited(_pollState()),
    );
    _frameTimer = Timer.periodic(
      const Duration(milliseconds: 700),
      (_) {
        if (_open) unawaited(_fetchFrame());
      },
    );
  }

  @override
  void dispose() {
    _stateTimer?.cancel();
    _frameTimer?.cancel();
    _typeController.dispose();
    super.dispose();
  }

  Future<void> _pollState() async {
    if (_statePollInFlight) return;
    _statePollInFlight = true;
    try {
      final s = await widget.api.browserState();
      if (!mounted || s == null) return;
      setState(() => _state = s);
      if (s.open && _frame == null) unawaited(_fetchFrame());
    } finally {
      _statePollInFlight = false;
    }
  }

  Future<void> _fetchFrame() async {
    if (_frameFetchInFlight) return;
    _frameFetchInFlight = true;
    try {
      final bytes = await widget.api.fetchShot(
        '/browser/shot?t=${DateTime.now().millisecondsSinceEpoch}',
      );
      if (!mounted || bytes == null) return;
      setState(() => _frame = bytes);
    } finally {
      _frameFetchInFlight = false;
    }
  }

  void _applyState(BrowserState? s) {
    if (!mounted || s == null) return;
    setState(() => _state = s);
    unawaited(_fetchFrame());
  }

  Future<void> _loadBookmarks() async {
    try {
      final list = await widget.api.getBookmarks();
      if (!mounted) return;
      setState(() => _bookmarks = list);
    } catch (_) {
      // bookmarks are a bonus — the panel works without them
    }
  }

  /// "Bookmark": save the page currently open in the panel. Same URL
  /// twice just updates the title — no duplicates.
  Future<void> _saveBookmark() async {
    final url = _state?.url ?? '';
    if (url.isEmpty) {
      ScaffoldMessenger.of(context).showSnackBar(
        const SnackBar(content: Text('No page is open to bookmark yet.')),
      );
      return;
    }
    var title = url;
    try {
      final u = Uri.parse(url);
      title = u.host + u.path;
    } catch (_) {
      title = url;
    }
    try {
      await widget.api.saveBookmark(url, title);
      if (!mounted) return;
      ScaffoldMessenger.of(context).showSnackBar(
        const SnackBar(content: Text('Bookmarked')),
      );
      await _loadBookmarks();
    } catch (e) {
      if (!mounted) return;
      ScaffoldMessenger.of(context).showSnackBar(
        SnackBar(
          content: Text("Couldn't save the bookmark: $e"),
          backgroundColor: LindaTheme.danger,
        ),
      );
    }
  }

  /// Reopen a saved page in the agent browser — it shows live in the
  /// panel, like a page the agent opened itself.
  Future<void> _openBookmark(Bookmark b) async {
    final s = await widget.api.openBrowserUrl(b.url);
    if (!mounted) return;
    if (s != null) {
      _applyState(s);
      ScaffoldMessenger.of(context).showSnackBar(
        SnackBar(content: Text('Opened ${b.title}')),
      );
    } else {
      ScaffoldMessenger.of(context).showSnackBar(
        const SnackBar(
          content: Text("Couldn't open that page."),
          backgroundColor: LindaTheme.danger,
        ),
      );
    }
  }

  Future<void> _deleteBookmark(Bookmark b) async {
    try {
      await widget.api.deleteBookmark(b.id);
      await _loadBookmarks();
    } catch (_) {
      if (!mounted) return;
      ScaffoldMessenger.of(context).showSnackBar(
        const SnackBar(
          content: Text("Couldn't remove the bookmark."),
          backgroundColor: LindaTheme.danger,
        ),
      );
    }
  }

  Future<void> _toggleControl() async {
    final s = await widget.api.browserControl(_controlled ? 'release' : 'take');
    _applyState(s);
  }

  /// "Stop task": ask the server to stop the running task.
  Future<void> _stopTask() async {
    if (_stopping) return;
    setState(() => _stopping = true);
    final res = await widget.api.browserStop();
    if (!mounted) return;
    setState(() => _stopping = false);
    final message = (res?['message'] as String?) ??
        "The stop request didn't reach the server — try again.";
    ScaffoldMessenger.of(context).showSnackBar(
      SnackBar(
        content: Text(message),
        backgroundColor: res?['ok'] == true ? null : LindaTheme.danger,
      ),
    );
  }

  /// "Open browser": the live view, full screen (tap to close).
  Future<void> _openBrowser() async {
    if (_frame == null) await _fetchFrame();
    if (!mounted) return;
    final frame = _frame;
    if (frame == null) {
      ScaffoldMessenger.of(context).showSnackBar(
        const SnackBar(content: Text('Loading the live view…')),
      );
      return;
    }
    await showDialog<void>(
      context: context,
      builder: (dialogContext) => Dialog.fullscreen(
        backgroundColor: const Color(0xD103130E),
        child: GestureDetector(
          onTap: () => Navigator.of(dialogContext).pop(),
          child: Center(
            child: Padding(
              padding: const EdgeInsets.all(18),
              child: ClipRRect(
                borderRadius: BorderRadius.circular(12),
                child: Image.memory(frame, fit: BoxFit.contain),
              ),
            ),
          ),
        ),
      ),
    );
  }

  Future<void> _sendInput(Map<String, dynamic> input) async {
    final s = await widget.api.browserInput(input);
    _applyState(s);
  }

  void _onTap(TapDownDetails details, Size size) {
    if (!_controlled || size.width == 0 || size.height == 0) return;
    final x = (details.localPosition.dx / size.width * _viewportW)
        .clamp(0.0, _viewportW);
    final y = (details.localPosition.dy / size.height * _viewportH)
        .clamp(0.0, _viewportH);
    unawaited(_sendInput({'type': 'click', 'x': x, 'y': y}));
  }

  void _sendType() {
    final text = _typeController.text;
    if (text.isEmpty) return;
    _typeController.clear();
    unawaited(_sendInput({'type': 'type', 'text': text}));
  }

  @override
  Widget build(BuildContext context) {
    final state = _state;
    if (state == null || !state.open) return const SizedBox.shrink();
    final controlled = state.userControlled;
    return Container(
      margin: const EdgeInsets.fromLTRB(12, 0, 12, 8),
      decoration: BoxDecoration(
        color: LindaTheme.glassStrongFor(context),
        borderRadius: BorderRadius.circular(14),
        border: Border.all(
          color: controlled
              ? LindaTheme.accent
              : LindaTheme.borderFor(context),
          width: controlled ? 1.5 : 0.75,
        ),
        boxShadow: [
          BoxShadow(
            color: controlled
                ? LindaTheme.accent.withValues(alpha: 0.35)
                : const Color(0x23064E3B),
            blurRadius: controlled ? 16 : 8,
            offset: const Offset(0, 3),
          ),
        ],
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Padding(
            padding: const EdgeInsets.fromLTRB(11, 8, 11, 6),
            child: Row(
              children: [
                Container(
                  width: 8,
                  height: 8,
                  decoration: BoxDecoration(
                    shape: BoxShape.circle,
                    color: controlled
                        ? LindaTheme.accent
                        : const Color(0xFF22C55E),
                  ),
                ),
                const SizedBox(width: 7),
                const Expanded(
                  child: Text(
                    'Browser — live',
                    style: TextStyle(
                      fontSize: 12.5,
                      fontWeight: FontWeight.w600,
                    ),
                  ),
                ),
                Text(
                  controlled ? 'You have control' : 'Linda is browsing…',
                  style: TextStyle(
                    fontSize: 11,
                    fontWeight: FontWeight.w600,
                    color: controlled
                        ? LindaTheme.accent
                        : LindaTheme.mutedFor(context),
                  ),
                ),
              ],
            ),
          ),
          Container(
            padding: const EdgeInsets.symmetric(horizontal: 11, vertical: 5),
            decoration: BoxDecoration(
              color: LindaTheme.isDark(context)
                  ? const Color(0x8C03130E)
                  : const Color(0x8CFFFDF5),
              border: Border(
                top: BorderSide(
                  color: LindaTheme.borderFor(context),
                  width: 0.75,
                ),
              ),
            ),
            child: Text(
              state.url,
              maxLines: 1,
              overflow: TextOverflow.ellipsis,
              style: TextStyle(
                fontSize: 11,
                color: LindaTheme.mutedFor(context),
              ),
            ),
          ),
          LayoutBuilder(
            builder: (context, constraints) {
              final w = constraints.maxWidth;
              final h = w * _viewportH / _viewportW;
              return GestureDetector(
                onTapDown: (d) => _onTap(d, Size(w, h)),
                child: SizedBox(
                  width: w,
                  height: h,
                  child: _frame == null
                      ? const Center(child: CircularProgressIndicator())
                      : Image.memory(_frame!, fit: BoxFit.fill),
                ),
              );
            },
          ),
          Padding(
            padding: const EdgeInsets.fromLTRB(11, 9, 11, 11),
            child: Row(
              children: [
                Expanded(
                  child: OutlinedButton(
                    onPressed: () => unawaited(_openBrowser()),
                    style: OutlinedButton.styleFrom(
                      padding: const EdgeInsets.symmetric(
                        horizontal: 4,
                        vertical: 10,
                      ),
                    ),
                    child: const FittedBox(
                      fit: BoxFit.scaleDown,
                      child: Text('Open browser'),
                    ),
                  ),
                ),
                const SizedBox(width: 7),
                Expanded(
                  child: FilledButton(
                    onPressed:
                        _stopping ? null : () => unawaited(_stopTask()),
                    style: FilledButton.styleFrom(
                      backgroundColor: LindaTheme.danger,
                      padding: const EdgeInsets.symmetric(
                        horizontal: 4,
                        vertical: 10,
                      ),
                    ),
                    child: FittedBox(
                      fit: BoxFit.scaleDown,
                      child: Text(_stopping ? '…' : 'Stop task'),
                    ),
                  ),
                ),
                const SizedBox(width: 7),
                Expanded(
                  child: FilledButton(
                    onPressed: () => unawaited(_toggleControl()),
                    style: FilledButton.styleFrom(
                      backgroundColor:
                          controlled ? LindaTheme.green : LindaTheme.accent,
                      padding: const EdgeInsets.symmetric(
                        horizontal: 4,
                        vertical: 10,
                      ),
                    ),
                    child: FittedBox(
                      fit: BoxFit.scaleDown,
                      child: Text(
                        controlled ? 'Give back to Linda' : 'Take control',
                      ),
                    ),
                  ),
                ),
                const SizedBox(width: 7),
                Expanded(
                  child: OutlinedButton(
                    onPressed: () => unawaited(_saveBookmark()),
                    style: OutlinedButton.styleFrom(
                      padding: const EdgeInsets.symmetric(
                        horizontal: 4,
                        vertical: 10,
                      ),
                    ),
                    child: const FittedBox(
                      fit: BoxFit.scaleDown,
                      child: Text('Bookmark'),
                    ),
                  ),
                ),
              ],
            ),
          ),
          if (_bookmarks.isNotEmpty)
            Padding(
              padding: const EdgeInsets.fromLTRB(11, 0, 11, 11),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  const Divider(height: 1),
                  const SizedBox(height: 6),
                  Text(
                    'Saved pages',
                    style: TextStyle(
                      fontSize: 11,
                      fontWeight: FontWeight.w700,
                      color: LindaTheme.mutedFor(context),
                    ),
                  ),
                  const SizedBox(height: 2),
                  ..._bookmarks.map(
                    (b) => Row(
                      children: [
                        Expanded(
                          child: TextButton(
                            onPressed: () => unawaited(_openBookmark(b)),
                            style: TextButton.styleFrom(
                              padding: const EdgeInsets.symmetric(
                                horizontal: 2,
                                vertical: 2,
                              ),
                              alignment: Alignment.centerLeft,
                            ),
                            child: Text(
                              b.title.isNotEmpty ? b.title : b.url,
                              maxLines: 1,
                              overflow: TextOverflow.ellipsis,
                              style: const TextStyle(fontSize: 13),
                            ),
                          ),
                        ),
                        IconButton(
                          icon: const LindaIcon('close', size: 14),
                          tooltip: 'Remove bookmark',
                          padding: EdgeInsets.zero,
                          constraints: const BoxConstraints(),
                          onPressed: () => unawaited(_deleteBookmark(b)),
                        ),
                      ],
                    ),
                  ),
                ],
              ),
            ),
          if (controlled)
            Padding(
              padding: const EdgeInsets.fromLTRB(11, 0, 11, 11),
              child: Row(
                children: [
                  Expanded(
                    child: TextField(
                      controller: _typeController,
                      decoration: const InputDecoration(
                        hintText: 'Type into the browser…',
                        isDense: true,
                      ),
                      onSubmitted: (_) => _sendType(),
                    ),
                  ),
                  const SizedBox(width: 7),
                  FilledButton(
                    onPressed: _sendType,
                    child: const Text('Send'),
                  ),
                  const SizedBox(width: 7),
                  OutlinedButton(
                    onPressed: () => unawaited(
                      _sendInput({'type': 'key', 'key': 'Enter'}),
                    ),
                    child: const Text('Enter'),
                  ),
                ],
              ),
            ),
        ],
      ),
    );
  }
}

class _StepCard extends StatelessWidget {
  const _StepCard({required this.step, required this.api});

  final TaskStep step;
  final ApiClient api;

  @override
  Widget build(BuildContext context) {
    final shot = step.shot;
    return Card(
      margin: const EdgeInsets.only(bottom: 8),
      child: Padding(
        padding: const EdgeInsets.all(11),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Text(
              '#${step.n} ${step.action}',
              style: const TextStyle(fontWeight: FontWeight.w600),
            ),
            if (step.thought.isNotEmpty) ...[
              const SizedBox(height: 2),
              Text(
                step.thought,
                style: TextStyle(
                  color: LindaTheme.mutedFor(context),
                  fontSize: 12,
                ),
              ),
            ],
            if (step.result.isNotEmpty) ...[
              const SizedBox(height: 6),
              Container(
                width: double.infinity,
                padding: const EdgeInsets.all(8),
                decoration: BoxDecoration(
                  color: LindaTheme.isDark(context)
                      ? const Color(0xFF06231A)
                      : const Color(0xFFEEF8F1),
                  borderRadius: BorderRadius.circular(8),
                  border: Border.all(
                    color: LindaTheme.isDark(context)
                        ? LindaTheme.darkBorder
                        : const Color(0xFFCFE3D4),
                  ),
                ),
                child: Text(step.result, style: const TextStyle(fontSize: 12)),
              ),
            ],
            // Live view: browser steps show what the agent's browser sees.
            if (shot != null && shot.isNotEmpty) ...[
              const SizedBox(height: 8),
              FutureBuilder<Uint8List?>(
                future: _shotFutures.putIfAbsent(shot, () => api.fetchShot(shot)),
                builder: (context, snap) {
                  final bytes = snap.data;
                  if (bytes == null) return const SizedBox.shrink();
                  return ClipRRect(
                    borderRadius: BorderRadius.circular(8),
                    child: Image.memory(
                      bytes,
                      width: double.infinity,
                      fit: BoxFit.contain,
                    ),
                  );
                },
              ),
            ],
          ],
        ),
      ),
    );
  }
}
