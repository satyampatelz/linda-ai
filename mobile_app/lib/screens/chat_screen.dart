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
    this.active = true,
    super.key,
  });

  final ApiClient api;
  final VoidCallback onAuthError;

  /// True while the Chat tab is visible — the browser panel only
  /// polls while it can actually be seen.
  final bool active;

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
  // One task poll at a time: on a slow connection a poll can take
  // longer than the 900ms tick, and overlapping polls resolve out of
  // order — flashing an older partial reply over a newer one — while
  // piling up requests. A skipped tick is covered by the next one.
  bool _polling = false;
  int _pollFailures = 0; // consecutive failed polls (see _pollOnce)
  List<TaskStep> _steps = [];
  PendingApproval? _pendingApproval;
  bool _sending = false;

  // Side chats: the conversation currently open + all conversations
  // (most recently active first), mirroring the PWA's Chats list.
  int? _conversationId;
  List<Conversation> _conversations = [];

  // Editing an earlier message: the history index being replaced
  // (null when composing a fresh message).
  int? _editingHistoryIndex;

  // The composer's unsent draft from before editing started, kept
  // aside so editing never clobbers it: cancel (or sending the
  // edit) puts it back. Null when not editing.
  String? _preEditDraft;

  // The open chat's history failed to load: the transcript on
  // screen is not the server's, so sending/editing would act on
  // unseen history (wrong conversation contents / edit index).
  // Blocked until a history load succeeds or a fresh chat opens.
  bool _historyLoadFailed = false;

  // Composer draft: saved per open chat (debounced) as the user types.
  Timer? _draftTimer;

  // Secure credential box (v0.7): pending token/ID requests, shown as
  // masked input cards in the chat. Dismissed ones stay hidden for
  // this session.
  List<MessagingPending> _pendingCredentials = [];
  final Set<String> _dismissedPending = {};

  // Voice: mic input + spoken replies (fully on-device, free).
  final VoiceService _voice = VoiceService();
  bool _listening = false;
  bool _listenStarting = false; // recognizer still initialising
  int _speakingIndex = -1;
  String _listenBaseText = '';
  Timer? _listenWatchdog;

  @override
  void initState() {
    super.initState();
    _input.addListener(_onInputChanged);
    _initConversations();
    _checkMessagingPending();
  }

  /// First open always starts a fresh new chat — the last old chat
  /// is NOT reopened. Old chats stay untouched in history; the fresh
  /// chat is created server-side by its first message, so opening
  /// the app never litters history with empty chats.
  Future<void> _initConversations() async {
    _conversationId = null;
    await _loadConversations();
    final draft = await DraftPrefs.loadDraft(null);
    if (!mounted) return;
    // Not if the user already typed/sent meanwhile.
    if (draft != null &&
        _input.text.isEmpty &&
        _taskId == null &&
        !_sending &&
        _conversationId == null) {
      setState(() => _input.text = draft);
    }
  }

  /// Voice belongs to the chat it started in: switching chats
  /// stops a spoken reply (its badge index would point at a
  /// different message) and a listening session (its transcript
  /// would land in the new chat's composer).
  void _stopVoiceForSwitch() {
    unawaited(_voice.stopSpeaking());
    if (_listening) unawaited(_voice.stopListening());
    _speakingIndex = -1;
    _listening = false;
  }

  /// Open a fresh, empty new chat (nothing created server-side yet).
  void _openFreshChat() {
    _stopVoiceForSwitch();
    _flushDraft();
    _historyLoadGen++; // drop any in-flight history load
    setState(() {
      _conversationId = null;
      _editingHistoryIndex = null;
      _preEditDraft = null;
      _historyLoadFailed = false;
      _steps = [];
      _pendingApproval = null;
      _messages
        ..clear()
        ..add(_welcome());
    });
    unawaited(
      DraftPrefs.loadDraft(null).then((draft) {
        if (mounted &&
            draft != null &&
            _input.text.isEmpty &&
            _conversationId == null) {
          setState(() => _input.text = draft);
        }
      }),
    );
  }

  Future<void> _loadConversations() async {
    try {
      final convs = await widget.api.getConversations();
      if (mounted) setState(() => _conversations = convs);
    } catch (_) {
      // server down — keep the list we have
    }
  }

  // Guards the history race: switching chats fast can leave two
  // loads in flight, and a slow response for the chat the user
  // already left must not overwrite the new chat's transcript (the
  // PWA had the same bug — a stale load mixed both transcripts).
  int _historyLoadGen = 0;

  /// Restore one side chat's saved transcript (v0.9) below the welcome
  /// bubble. With no id, the server resolves (or creates) the chat.
  Future<void> _loadChatHistory(int? conversationId) async {
    final gen = ++_historyLoadGen;
    (List<ChatHistoryMessage>, int?) result;
    try {
      result = await widget.api.getChatHistory(conversationId: conversationId);
    } catch (_) {
      if (!mounted || gen != _historyLoadGen) return;
      // Do not leave the previous chat's transcript on screen under
      // this chat's id — sending/editing would act on the wrong
      // conversation. Show an honest empty chat + why, and block
      // send/edit until this chat's history actually loads.
      setState(() {
        _historyLoadFailed = true;
        _messages
          ..clear()
          ..add(_welcome());
      });
      _showError(
        "Couldn't load this chat — check the connection and open it again.",
      );
      return;
    }
    if (!mounted || gen != _historyLoadGen) return;
    final (history, resolvedId) = result;
    setState(() {
      _historyLoadFailed = false;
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
    if (!mounted || gen != _historyLoadGen) return;
    if (draft != null && _input.text.isEmpty) {
      setState(() => _input.text = draft);
    }
  }

  /// Composer draft auto-save: every keystroke restarts a 400ms
  /// timer; when it fires, the draft is saved for the open chat.
  void _onInputChanged() {
    _draftTimer?.cancel();
    _draftTimer = Timer(const Duration(milliseconds: 400), _saveDraftNow);
  }

  void _saveDraftNow() {
    // While editing, the composer holds the old message's text —
    // auto-saving it would overwrite the real unsent draft.
    if (_editingHistoryIndex != null) return;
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
    if (_taskId != null || _sending || _historyLoadFailed) return;
    // _messages[0] is the welcome bubble, not history.
    final historyIndex = listIndex - 1;
    if (historyIndex < 0) return;
    if (_editingHistoryIndex == null) {
      // Keep the unsent draft aside (and persist it now, before the
      // composer is overwritten) so editing never clobbers it.
      // Switching straight to editing another message keeps the
      // original pre-edit draft.
      _preEditDraft = _input.text;
      _flushDraft();
    }
    setState(() {
      _editingHistoryIndex = historyIndex;
      _input.text = _messages[listIndex].text;
    });
    _scrollToBottom();
  }

  void _cancelEdit() {
    setState(() {
      _editingHistoryIndex = null;
      // Put back the draft from before editing, not an empty box.
      _input.text = _preEditDraft ?? '';
      _preEditDraft = null;
    });
  }

  /// Switch to another side chat. Blocked while a task runs — the
  /// reply always lands in the chat it was sent from.
  Future<void> _openConversation(int id, {bool silent = false}) async {
    // _sending counts too: between tapping Send and the task id
    // arriving there is no task yet, and switching then used to
    // clear the transcript so the reply landed nowhere.
    if (_taskId != null || _sending) {
      if (!silent) {
        _showError('Wait for the current task to finish, or stop it first.');
      }
      return;
    }
    _stopVoiceForSwitch();
    // Keep the old chat's unsent draft, clear the composer for the
    // new chat (its own draft is restored by _loadChatHistory).
    _flushDraft();
    _input.clear();
    if (mounted) {
      setState(() {
        _editingHistoryIndex = null;
        _preEditDraft = null;
      });
    }
    _conversationId = id;
    _steps = [];
    _pendingApproval = null;
    await _loadChatHistory(id);
  }

  Future<void> _newConversation() async {
    if (_taskId != null || _sending) {
      _showError('Wait for the current task to finish, or stop it first.');
      return;
    }
    _input.clear();
    _openFreshChat();
  }

  Future<void> _deleteConversation(Conversation c) async {
    if ((_taskId != null || _sending) && c.id == _conversationId) {
      _showError('Wait for the current task to finish, or stop it first.');
      return;
    }
    final ok = await showDialog<bool>(
      context: context,
      builder: (context) => AlertDialog(
        title: const Text('Delete chat?'),
        content: Text('Delete chat "${c.title}"? Its messages will be gone.'),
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
        // Deleted the open chat — land on a fresh new chat.
        _input.clear();
        _openFreshChat();
      }
    } catch (e) {
      _handleApiError(e);
    }
  }

  /// Rename a side chat from the history list. The dialog is
  /// prefilled with the current title; saving PATCHes the server
  /// and refreshes the list. An older server without the endpoint
  /// shows a snackbar instead of crashing.
  Future<void> _renameConversation(Conversation c) async {
    final controller = TextEditingController(text: c.title);
    final title = await showDialog<String>(
      context: context,
      builder: (dialogContext) => _OwnTextController(
        controller: controller,
        child: AlertDialog(
          title: const Text('Rename chat'),
          content: TextField(
            controller: controller,
            autofocus: true,
            maxLength: 80,
            textInputAction: TextInputAction.done,
            decoration: const InputDecoration(hintText: 'Chat name'),
            onSubmitted: (v) => Navigator.pop(dialogContext, v.trim()),
          ),
          actions: [
            TextButton(
              onPressed: () => Navigator.pop(dialogContext),
              child: const Text('Cancel'),
            ),
            FilledButton(
              onPressed: () =>
                  Navigator.pop(dialogContext, controller.text.trim()),
              child: const Text('Save'),
            ),
          ],
        ),
      ),
    );
    if (title == null || title.isEmpty || title == c.title || !mounted) {
      return;
    }
    try {
      await widget.api.renameConversation(c.id, title);
      await _loadConversations();
    } catch (_) {
      if (!mounted) return;
      ScaffoldMessenger.of(context).showSnackBar(
        const SnackBar(
          content: Text(
            "Couldn't rename — this server doesn't support it yet.",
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
      'Jan',
      'Feb',
      'Mar',
      'Apr',
      'May',
      'Jun',
      'Jul',
      'Aug',
      'Sep',
      'Oct',
      'Nov',
      'Dec',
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
    _draftTimer?.cancel();
    unawaited(_voice.dispose());
    _input.dispose();
    _scroll.dispose();
    super.dispose();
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

  /// Send the composer text — or, with [retryText], re-send the
  /// user message an error reply belongs to, from its Retry button
  /// (the composer and any draft/edit in progress stay untouched).
  Future<void> _send({String? retryText}) async {
    final text = (retryText ?? _input.text).trim();
    if (text.isEmpty || _taskId != null || _sending) return;
    if (_historyLoadFailed) {
      // The transcript on screen isn't the server's — sending now
      // would append to a chat whose history never loaded.
      _showError("This chat didn't load — open it again before sending.");
      return;
    }
    // Draft to put back if this send is an edit (see below).
    String? restoreDraft;
    setState(() => _sending = true);
    // Editing an earlier message: first cut the transcript back to
    // just before it, so the edited text takes its place. If the
    // server can't truncate (older version), stop here — do not resend.
    if (retryText == null && _editingHistoryIndex != null) {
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
      restoreDraft = _preEditDraft;
      setState(() {
        _messages.removeRange(keep + 1, _messages.length);
        _editingHistoryIndex = null;
        _preEditDraft = null;
      });
    }
    await _voice.stopSpeaking(); // a new message silences the old reply
    if (!mounted) return;
    setState(() => _speakingIndex = -1);
    if (retryText == null) {
      if (restoreDraft != null) {
        // The edit is sent; the draft from before editing goes
        // back into the composer instead of being cleared away.
        _input.text = restoreDraft;
      } else {
        _input.clear();
        unawaited(DraftPrefs.clearDraft(_conversationId));
      }
    }
    setState(() {
      _messages.add(_ChatMsg(role: 'user', text: text));
      _messages.add(_ChatMsg(role: 'agent', text: 'Working…', isWorking: true));
      _steps = [];
      _pendingApproval = null;
      _sending = true;
    });
    _scrollToBottom();
    try {
      final (taskId, conversationId) = await widget.api.startChat(
        text,
        conversationId: _conversationId,
        newConversation: _conversationId == null,
      );
      if (!mounted) return;
      if (conversationId != null) _conversationId = conversationId;
      unawaited(_loadConversations()); // fresh chat now in history
      _taskId = taskId;
      _pollFailures = 0;
      setState(() => _sending = false);
      _startPolling();
    } catch (e) {
      if (!mounted) return;
      setState(() {
        _sending = false;
        final idx = _messages.lastIndexWhere(
          (m) => m.role == 'agent' && m.isWorking,
        );
        if (idx >= 0) {
          _messages[idx] = _ChatMsg(
            role: 'agent',
            text: 'Error: ${e.toString()}',
            isError: true,
          );
        }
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
    if (taskId == null || _polling) return;
    _polling = true;
    try {
      LindaTask task;
      try {
        task = await widget.api.getTask(taskId);
        _pollFailures = 0;
      } on ApiException catch (e) {
        if (!mounted || _taskId != taskId) return;
        if (e.statusCode == 404) {
          // Task gone (server restarted) — finish with an error
          // instead of polling a 404 forever with the composer
          // locked, like the PWA does.
          _finishWithError(
            'the task was lost (the server may have restarted). '
            'Send the message again.',
          );
          return;
        }
        _notePollFailure();
        return;
      } catch (_) {
        if (!mounted || _taskId != taskId) return;
        _notePollFailure();
        return;
      }
      if (!mounted || _taskId != taskId) return;
      setState(() {
        _steps = task.steps;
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
    } finally {
      _polling = false;
    }
  }

  /// A failed poll is usually a transient hiccup — but not forever:
  /// after ~45 in a row (server down / network gone) the working
  /// bubble becomes an error with Retry instead of spinning with
  /// the composer locked until the app is restarted.
  void _notePollFailure() {
    if (++_pollFailures < 45) return;
    _finishWithError(
      "lost contact with the server while working. "
      'Check the connection, then retry.',
    );
  }

  void _finishWithError(String error) {
    _pollTimer?.cancel();
    _pollTimer = null;
    _taskId = null;
    _pollFailures = 0;
    if (!mounted) return;
    setState(() {
      _pendingApproval = null;
      final idx = _messages.lastIndexWhere(
        (m) => m.role == 'agent' && m.isWorking,
      );
      if (idx >= 0) {
        _messages[idx] = _ChatMsg(
          role: 'agent',
          text: 'Error: $error',
          isError: true,
        );
      }
    });
    _scrollToBottom();
  }

  /// The user message an error reply at [errorIndex] belongs to:
  /// the nearest user bubble above it. Retrying an OLD error must
  /// re-send that message, not the newest one in the chat.
  String? _retryTextFor(int errorIndex) {
    for (var i = errorIndex - 1; i > 0; i--) {
      final m = _messages[i];
      if (m.role == 'user' && m.text.trim().isNotEmpty) return m.text;
    }
    return null;
  }

  void _retryFor(int errorIndex) {
    if (_taskId != null || _sending) return;
    final text = _retryTextFor(errorIndex);
    if (text == null) return;
    unawaited(_send(retryText: text));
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
    // Capture the finished message + its conversation now, before
    // any await: auto-speak must read THIS reply, and only if the
    // user is still in this chat when the preference loads.
    _ChatMsg? finished;
    final finishedConversationId = _conversationId;
    setState(() {
      final idx = _messages.lastIndexWhere(
        (m) => m.role == 'agent' && m.isWorking,
      );
      if (idx >= 0) {
        finished = _ChatMsg(
          role: 'agent',
          text: text,
          isError: task.status == 'error',
        );
        _messages[idx] = finished!;
      }
    });
    _scrollToBottom();
    if (task.status == 'done' && finished != null) {
      unawaited(_maybeAutoSpeak(finished!, finishedConversationId));
    }
    // If this task asked for messaging credentials, show the secure box.
    unawaited(_checkMessagingPending());
    // The chat's title/order may have changed — refresh the list.
    unawaited(_loadConversations());
  }

  /// Auto-speak (Settings, default OFF): read a finished reply
  /// aloud. [finished] and [conversationId] are captured by the
  /// caller before this await — if the chat changed meanwhile
  /// (the finished bubble is no longer on screen), stay silent
  /// instead of reading some other chat's last message.
  Future<void> _maybeAutoSpeak(_ChatMsg finished, int? conversationId) async {
    final autoSpeak = await VoicePrefs.loadAutoSpeak();
    if (!mounted || !autoSpeak) return;
    if (_conversationId != conversationId) return;
    final idx = _messages.indexWhere((m) => identical(m, finished));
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
      await _voice.stopListening();
      return; // the watchdog clears the listening UI
    }
    _listenBaseText = _input.text.trim();
    setState(() => _listening = true);
    _listenStarting = true;
    _startListenWatchdog();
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
    // If listening failed fast (no permission etc.), clear the UI
    // now; the watchdog covers the recognizer stopping on its own.
    if (mounted && _listening && !_voice.isListening) {
      setState(() => _listening = false);
    }
  }

  /// The recognizer stops on its own when the user pauses; poll its
  /// state so the listening UI always matches reality.
  void _startListenWatchdog() {
    _listenWatchdog?.cancel();
    _listenWatchdog = Timer.periodic(const Duration(milliseconds: 300), (_) {
      // While the recognizer is still initialising, isListening is
      // false even though listening is about to start — clearing
      // the UI then left it listening with no indicator, and the
      // next mic tap started a second session.
      if (_listenStarting) return;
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
      builder: (context) => _StepsSheet(api: widget.api, steps: () => _steps),
    );
  }

  /// Chat history sheet: tap an old chat to open it, rename or
  /// delete it from the list, and search — the search box lives
  /// INSIDE this history sheet only (there is no search UI on the
  /// chat screen itself). Search asks the server
  /// (GET /conversations/search: title or message text); on an
  /// older server it falls back to filtering titles locally.
  Future<void> _openChatsSheet() async {
    unawaited(_loadConversations());
    final searchCtrl = TextEditingController();
    var query = '';
    List<Conversation>? searchResults;
    Timer? searchTimer;
    var searchGen = 0;
    // The sheet is its own route: an in-flight search (or a
    // rename/delete refresh) can complete after the user closed
    // it, and setSheetState then throws "setState after dispose"
    // (and rebuilt the search field with a disposed controller).
    var sheetOpen = true;

    Future<void> runSearch(
      String q,
      void Function(void Function()) setSheetState,
    ) async {
      final gen = ++searchGen;
      if (q.trim().isEmpty) {
        if (sheetOpen) setSheetState(() => searchResults = null);
        return;
      }
      try {
        final results = await widget.api.searchConversations(q.trim());
        if (gen != searchGen || !sheetOpen) return; // newer keystroke / closed
        setSheetState(() => searchResults = results);
      } catch (_) {
        // Older server: filter the loaded titles instead.
        if (gen != searchGen || !sheetOpen) return;
        final needle = q.trim().toLowerCase();
        setSheetState(
          () => searchResults = _conversations
              .where((c) => c.title.toLowerCase().contains(needle))
              .toList(),
        );
      }
    }

    await showModalBottomSheet<void>(
      context: context,
      isScrollControlled: true,
      backgroundColor: Colors.transparent,
      builder: (sheetContext) {
        return _OwnTextController(
          controller: searchCtrl,
          child: StatefulBuilder(
            builder: (sheetContext, setSheetState) {
              final shown = searchResults ?? _conversations;
              // Bounded height, like the steps sheet — unbounded,
              // the sheet sized itself past the screen.
              return SizedBox(
                height: MediaQuery.of(sheetContext).size.height * 0.94,
                child: DraggableScrollableSheet(
                  initialChildSize: 0.78,
                  minChildSize: 0.4,
                  maxChildSize: 0.92,
                  builder: (context, scrollController) {
                    return Container(
                      decoration: BoxDecoration(
                        color: LindaTheme.sheetFor(context),
                        borderRadius: const BorderRadius.vertical(
                          top: Radius.circular(24),
                        ),
                        border: Border.all(
                          color: LindaTheme.borderFor(context),
                          width: 0.75,
                        ),
                      ),
                      child: Column(
                        children: [
                          const SizedBox(height: 10),
                          Container(
                            width: 42,
                            height: 4,
                            decoration: BoxDecoration(
                              color: LindaTheme.mutedFor(
                                context,
                              ).withValues(alpha: 0.35),
                              borderRadius: BorderRadius.circular(999),
                            ),
                          ),
                          Padding(
                            padding: const EdgeInsets.fromLTRB(16, 10, 8, 4),
                            child: Row(
                              mainAxisAlignment: MainAxisAlignment.spaceBetween,
                              children: [
                                const Text(
                                  'Chat history',
                                  style: TextStyle(
                                    fontSize: 17,
                                    fontWeight: FontWeight.w800,
                                    letterSpacing: -0.2,
                                  ),
                                ),
                                IconButton(
                                  icon: const LindaIcon('close', size: 20),
                                  tooltip: 'Close',
                                  onPressed: () => Navigator.pop(sheetContext),
                                ),
                              ],
                            ),
                          ),
                          Padding(
                            padding: const EdgeInsets.fromLTRB(16, 4, 16, 10),
                            child: TextField(
                              controller: searchCtrl,
                              autocorrect: false,
                              decoration: InputDecoration(
                                hintText: 'Search chats…',
                                prefixIcon: const Padding(
                                  padding: EdgeInsets.all(12),
                                  child: LindaIcon('search', size: 18),
                                ),
                                suffixIcon: query.isEmpty
                                    ? null
                                    : IconButton(
                                        icon: const LindaIcon(
                                          'close',
                                          size: 16,
                                        ),
                                        tooltip: 'Clear search',
                                        onPressed: () {
                                          searchCtrl.clear();
                                          query = '';
                                          searchGen++;
                                          setSheetState(
                                            () => searchResults = null,
                                          );
                                        },
                                      ),
                                border: OutlineInputBorder(
                                  borderRadius: BorderRadius.circular(999),
                                ),
                                enabledBorder: OutlineInputBorder(
                                  borderRadius: BorderRadius.circular(999),
                                  borderSide: BorderSide(
                                    color: LindaTheme.fieldBorderFor(context),
                                  ),
                                ),
                                focusedBorder: OutlineInputBorder(
                                  borderRadius: BorderRadius.circular(999),
                                  borderSide: const BorderSide(
                                    color: LindaTheme.accent,
                                    width: 1.5,
                                  ),
                                ),
                                contentPadding: const EdgeInsets.symmetric(
                                  horizontal: 16,
                                  vertical: 10,
                                ),
                              ),
                              onChanged: (v) {
                                query = v;
                                searchTimer?.cancel();
                                searchTimer = Timer(
                                  const Duration(milliseconds: 300),
                                  () => unawaited(runSearch(v, setSheetState)),
                                );
                                setSheetState(() {});
                              },
                            ),
                          ),
                          Padding(
                            padding: const EdgeInsets.fromLTRB(16, 0, 16, 10),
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
                            child: shown.isEmpty
                                ? Center(
                                    child: Padding(
                                      padding: const EdgeInsets.all(24),
                                      child: Text(
                                        query.trim().isEmpty
                                            ? 'No chats yet — start a new one.'
                                            : 'No chats match your search.',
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
                                    itemCount: shown.length,
                                    itemBuilder: (context, i) {
                                      final c = shown[i];
                                      final active = c.id == _conversationId;
                                      return Container(
                                        margin: const EdgeInsets.only(
                                          bottom: 8,
                                        ),
                                        decoration: LindaTheme.glassDecoration(
                                          context,
                                          radius: 16,
                                          accentBorder: active,
                                        ),
                                        child: ListTile(
                                          shape: RoundedRectangleBorder(
                                            borderRadius: BorderRadius.circular(
                                              16,
                                            ),
                                          ),
                                          title: Text(
                                            c.title,
                                            maxLines: 1,
                                            overflow: TextOverflow.ellipsis,
                                            style: const TextStyle(
                                              fontWeight: FontWeight.w600,
                                            ),
                                          ),
                                          subtitle: Text(
                                            '${_formatChatDate(c.updatedAt)}'
                                            '${c.messageCount > 0 ? ' · ${c.messageCount} messages' : ''}',
                                            style: TextStyle(
                                              color: LindaTheme.mutedFor(
                                                context,
                                              ),
                                              fontSize: 12,
                                            ),
                                          ),
                                          trailing: Row(
                                            mainAxisSize: MainAxisSize.min,
                                            children: [
                                              IconButton(
                                                icon: const LindaIcon(
                                                  'edit',
                                                  size: 17,
                                                ),
                                                tooltip: 'Rename chat',
                                                onPressed: () async {
                                                  await _renameConversation(c);
                                                  if (!sheetOpen) return;
                                                  if (query.trim().isNotEmpty) {
                                                    await runSearch(
                                                      query,
                                                      setSheetState,
                                                    );
                                                  } else {
                                                    setSheetState(() {});
                                                  }
                                                },
                                              ),
                                              IconButton(
                                                icon: const LindaIcon(
                                                  'trash',
                                                  size: 17,
                                                ),
                                                tooltip: 'Delete chat',
                                                onPressed: () async {
                                                  await _deleteConversation(c);
                                                  if (!sheetOpen) return;
                                                  if (query.trim().isNotEmpty) {
                                                    await runSearch(
                                                      query,
                                                      setSheetState,
                                                    );
                                                  } else {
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
                        ],
                      ),
                    );
                  },
                ),
              );
            },
          ),
        );
      },
    );
    sheetOpen = false;
    searchGen++; // drop any in-flight search result
    searchTimer?.cancel();
    // searchCtrl is disposed by _OwnTextController on unmount.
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
                label: const Text('Chat history'),
                onPressed: () => unawaited(_openChatsSheet()),
                backgroundColor: LindaTheme.glassStrongFor(context),
              ),
              const SizedBox(width: 8),
              ActionChip(
                avatar: const LindaIcon('plus', size: 18),
                label: const Text('New chat'),
                onPressed: () => unawaited(_newConversation()),
                backgroundColor: LindaTheme.glassStrongFor(context),
              ),
            ],
          ),
        ),
        Expanded(
          child: ListView.builder(
            controller: _scroll,
            padding: const EdgeInsets.fromLTRB(12, 12, 12, 8),
            itemCount: _messages.length,
            itemBuilder: (context, i) {
              final m = _messages[i];
              return _MessageBubble(
                msg: m,
                speaking: _speakingIndex == i,
                onSpeak: () => _speakMessage(i),
                // Failed replies get Retry (re-sends the user
                // message that reply belongs to), like the PWA —
                // hidden while busy or when history didn't load.
                onRetry:
                    m.isError &&
                        _taskId == null &&
                        !_sending &&
                        !_historyLoadFailed &&
                        _retryTextFor(i) != null
                    ? () => _retryFor(i)
                    : null,
                fontSize: widget.fontSize,
                // My own saved messages (not the welcome bubble) get an
                // edit action while no task is running and the chat's
                // history actually loaded.
                onEdit:
                    m.role == 'user' &&
                        _taskId == null &&
                        !_sending &&
                        !_historyLoadFailed &&
                        i > 0
                    ? () => _startEdit(i)
                    : null,
              );
            },
          ),
        ),
        if (_pendingApproval != null)
          _ApprovalCard(approval: _pendingApproval!, onDecide: _decideApproval),
        for (final p in _pendingCredentials)
          _SecureCredentialCard(
            // Keyed: without it, dismissing the WhatsApp card let
            // its state (typed token included) be reused for the
            // Instagram card below it.
            key: ValueKey(p.key),
            api: widget.api,
            pending: p,
            onSaved: _checkMessagingPending,
            onDismiss: () => _dismissPending(p),
          ),
        _BrowserPanel(api: widget.api, active: widget.active),
        if (_steps.isNotEmpty || running)
          Padding(
            padding: const EdgeInsets.fromLTRB(12, 0, 12, 6),
            child: Align(
              alignment: Alignment.centerLeft,
              child: ActionChip(
                avatar: const LindaIcon('list', size: 18),
                label: Text('Live steps (${_steps.length}) — tap to view'),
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
              padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 7),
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
                  IconButton(
                    onPressed: _cancelEdit,
                    tooltip: 'Cancel editing',
                    padding: EdgeInsets.zero,
                    constraints: const BoxConstraints.tightFor(
                      width: 44,
                      height: 44,
                    ),
                    icon: const LindaIcon('close', size: 18),
                  ),
                ],
              ),
            ),
          ),
        _Composer(
          controller: _input,
          running: running,
          sending: _sending,
          sendBlocked: _historyLoadFailed,
          listening: _listening,
          onSend: _send,
          onStop: _stop,
          onMic: _toggleMic,
        ),
      ],
    );
  }
}

/// Live steps sheet. A modal sheet is its own route — the chat's
/// setState never rebuilds it, so the old sheet showed a frozen
/// snapshot while calling itself "Live". This one re-reads the
/// chat's step list on a timer while it is open.
/// Owns a TextEditingController created outside a route (dialog /
/// sheet) and disposes it when the route's widget actually
/// unmounts. Disposing when the route future completes is too
/// early — the exit animation keeps rebuilding the TextField and
/// throws "used after being disposed".
class _OwnTextController extends StatefulWidget {
  const _OwnTextController({required this.controller, required this.child});

  final TextEditingController controller;
  final Widget child;

  @override
  State<_OwnTextController> createState() => _OwnTextControllerState();
}

class _OwnTextControllerState extends State<_OwnTextController> {
  @override
  void dispose() {
    widget.controller.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) => widget.child;
}

class _StepsSheet extends StatefulWidget {
  const _StepsSheet({required this.api, required this.steps});

  final ApiClient api;
  final List<TaskStep> Function() steps;

  @override
  State<_StepsSheet> createState() => _StepsSheetState();
}

class _StepsSheetState extends State<_StepsSheet> {
  Timer? _timer;

  @override
  void initState() {
    super.initState();
    _timer = Timer.periodic(const Duration(milliseconds: 900), (_) {
      if (mounted) setState(() {});
    });
  }

  @override
  void dispose() {
    _timer?.cancel();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final steps = widget.steps();
    // Bounded height: an unbounded DraggableScrollableSheet in a
    // modal bottom sheet sizes itself past the screen, leaving
    // most of the sheet below the fold.
    return SizedBox(
      height: MediaQuery.of(context).size.height * 0.92,
      child: DraggableScrollableSheet(
        initialChildSize: 0.7,
        minChildSize: 0.4,
        maxChildSize: 0.9,
        builder: (context, scrollController) {
          return Container(
            decoration: BoxDecoration(
              color: LindaTheme.sheetFor(context),
              borderRadius: const BorderRadius.vertical(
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
                  child: steps.isEmpty
                      ? Center(
                          child: Padding(
                            padding: const EdgeInsets.all(24),
                            child: Text(
                              'Your agent\'s steps will appear here live.',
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
                          itemCount: steps.length,
                          itemBuilder: (context, i) {
                            return _StepCard(step: steps[i], api: widget.api);
                          },
                        ),
                ),
              ],
            ),
          );
        },
      ),
    );
  }
}

/// A message-corner badge (speaker / retry / edit): the visible
/// circle stays 30px, but the tap target is 44px and it carries a
/// tooltip, so screen readers announce it as a labelled button
/// instead of an unlabelled ink well.
class _BadgeButton extends StatelessWidget {
  const _BadgeButton({
    required this.tooltip,
    required this.onPressed,
    required this.decoration,
    required this.icon,
  });

  final String tooltip;
  final VoidCallback onPressed;
  final BoxDecoration decoration;
  final Widget icon;

  @override
  Widget build(BuildContext context) {
    return SizedBox(
      width: 44,
      height: 44,
      child: Stack(
        alignment: Alignment.center,
        children: [
          Container(width: 30, height: 30, decoration: decoration),
          IconButton(
            onPressed: onPressed,
            tooltip: tooltip,
            padding: EdgeInsets.zero,
            constraints: const BoxConstraints.tightFor(width: 44, height: 44),
            icon: icon,
          ),
        ],
      ),
    );
  }
}

class _MessageBubble extends StatelessWidget {
  const _MessageBubble({
    required this.msg,
    required this.onSpeak,
    required this.speaking,
    this.onEdit,
    this.onRetry,
    this.fontSize = 'medium',
  });

  final _ChatMsg msg;
  final VoidCallback onSpeak;
  final bool speaking;
  final VoidCallback? onEdit;
  final VoidCallback? onRetry;

  /// Chat text size from Settings (small / medium / large).
  final String fontSize;

  @override
  Widget build(BuildContext context) {
    final isUser = msg.role == 'user';
    final bubble = Align(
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
                      horizontal: 15,
                      vertical: 11,
                    ),
                    decoration: BoxDecoration(
                      gradient: isUser ? LindaTheme.userBubbleGradient : null,
                      color: isUser ? null : LindaTheme.agentBubbleFor(context),
                      borderRadius: BorderRadius.only(
                        topLeft: const Radius.circular(20),
                        topRight: const Radius.circular(20),
                        bottomLeft: Radius.circular(isUser ? 20 : 6),
                        bottomRight: Radius.circular(isUser ? 6 : 20),
                      ),
                      border: Border.all(
                        color: LindaTheme.borderFor(context),
                        width: 0.75,
                      ),
                      boxShadow: const [
                        BoxShadow(
                          color: Color(0x145A6EA0),
                          blurRadius: 2,
                          offset: Offset(0, 1),
                        ),
                        BoxShadow(
                          color: Color(0x265A6EA0),
                          blurRadius: 20,
                          offset: Offset(0, 6),
                        ),
                      ],
                    ),
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: [
                        if (msg.isWorking && (msg.partialText ?? '').isNotEmpty)
                          // The reply is streaming in — show it as it
                          // is generated, with a small spinner below.
                          Column(
                            crossAxisAlignment: CrossAxisAlignment.start,
                            children: [
                              Text(
                                msg.partialText!,
                                style: TextStyle(
                                  fontSize: LindaTheme.chatFontSize(fontSize),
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
                          Text(
                            msg.text,
                            style: TextStyle(
                              fontSize: LindaTheme.chatFontSize(fontSize),
                              height: 1.45,
                              color: isUser
                                  ? Colors.white
                                  : (msg.isError
                                        ? LindaTheme.danger
                                        : LindaTheme.textFor(context)),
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
                      right: -15,
                      bottom: -5,
                      child: _BadgeButton(
                        tooltip: speaking
                            ? 'Stop speaking'
                            : 'Listen to message',
                        onPressed: onSpeak,
                        decoration: BoxDecoration(
                          gradient: speaking ? LindaTheme.accentGradient : null,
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
                              color: Color(0x335A6EA0),
                              blurRadius: 12,
                              offset: Offset(0, 4),
                            ),
                          ],
                        ),
                        icon: speaking
                            ? const LindaIcon(
                                'speaker',
                                size: 17,
                                color: Colors.white,
                              )
                            : const LindaIcon('speaker', size: 17),
                      ),
                    ),
                  // Retry badge on a failed reply — same badge
                  // family, bottom-left corner.
                  if (!isUser && onRetry != null)
                    Positioned(
                      left: -15,
                      bottom: -5,
                      child: _BadgeButton(
                        tooltip: 'Retry',
                        onPressed: onRetry!,
                        decoration: BoxDecoration(
                          gradient: LindaTheme.accentGradient,
                          shape: BoxShape.circle,
                          border: Border.all(
                            color: LindaTheme.borderFor(context),
                            width: 0.75,
                          ),
                          boxShadow: const [
                            BoxShadow(
                              color: Color(0x335A6EA0),
                              blurRadius: 12,
                              offset: Offset(0, 4),
                            ),
                          ],
                        ),
                        icon: const LindaIcon(
                          'refresh',
                          size: 16,
                          color: Colors.white,
                        ),
                      ),
                    ),
                  // Edit badge on my own messages — loads the text into
                  // the composer; sending replaces it (and everything
                  // after it) via truncate. Mirrors the speaker badge
                  // on the bubble's bottom-left corner.
                  if (isUser && onEdit != null)
                    Positioned(
                      left: -15,
                      bottom: -5,
                      child: _BadgeButton(
                        tooltip: 'Edit message',
                        onPressed: onEdit!,
                        decoration: BoxDecoration(
                          color: LindaTheme.glassStrongFor(context),
                          shape: BoxShape.circle,
                          border: Border.all(
                            color: LindaTheme.borderFor(context),
                            width: 0.75,
                          ),
                          boxShadow: const [
                            BoxShadow(
                              color: Color(0x335A6EA0),
                              blurRadius: 12,
                              offset: Offset(0, 4),
                            ),
                          ],
                        ),
                        icon: const LindaIcon('edit', size: 16),
                      ),
                    ),
                ],
              ),
            ),
          ),
        ],
      ),
    );
    // Gentle one-shot entrance (fade + rise) when a bubble first
    // appears; skipped when the system asks for reduced motion.
    if (MediaQuery.of(context).disableAnimations) return bubble;
    return TweenAnimationBuilder<double>(
      tween: Tween(begin: 0, end: 1),
      duration: const Duration(milliseconds: 280),
      curve: Curves.easeOutCubic,
      builder: (context, t, child) => Opacity(
        opacity: t,
        child: Transform.translate(
          offset: Offset(0, 6 * (1 - t)),
          child: child,
        ),
      ),
      child: bubble,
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
            style: TextStyle(color: LindaTheme.mutedFor(context), fontSize: 13),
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
  void didUpdateWidget(_SecureCredentialCard oldWidget) {
    super.didUpdateWidget(oldWidget);
    for (final field in _orderedFields) {
      _controllers.putIfAbsent(field, TextEditingController.new);
    }
  }

  @override
  void dispose() {
    for (final c in _controllers.values) {
      c.dispose();
    }
    super.dispose();
  }

  List<String> get _orderedFields =>
      _order.where((f) => widget.pending.fields.contains(f)).toList();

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
              ? [Color(0xFF1B2340), Color(0xFF2A2140), Color(0xFF3A2F10)]
              : [Color(0xFFEEF2FF), Color(0xFFFDF4FF), Color(0xFFFFF7ED)],
        ),
        border: Border.all(color: const Color(0xFFC7D2FE)),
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
                child: Text(_saving ? 'Saving…' : 'Save — turn on auto-reply'),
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
    required this.sendBlocked,
    required this.listening,
    required this.onSend,
    required this.onStop,
    required this.onMic,
  });

  final TextEditingController controller;
  final bool running;
  final bool sending;

  /// History failed to load — Send stays disabled until it loads.
  final bool sendBlocked;
  final bool listening;
  final VoidCallback onSend;
  final VoidCallback onStop;
  final VoidCallback onMic;

  @override
  Widget build(BuildContext context) {
    return Container(
      margin: EdgeInsets.fromLTRB(
        10,
        4,
        10,
        10 + MediaQuery.of(context).padding.bottom,
      ),
      padding: const EdgeInsets.fromLTRB(8, 8, 8, 8),
      decoration: LindaTheme.glassDecoration(context, radius: 30),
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
                hintStyle: const TextStyle(color: Color(0xFF94A3C8)),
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
                          ? [Color(0xF51E2748), Color(0xEB2A3358)]
                          : [Color(0xF5FFFFFF), Color(0xEBE9E2FD)],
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
            FloatingActionButton(
              heroTag: 'stop',
              onPressed: onStop,
              tooltip: 'Stop task',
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
              onPressed: (running || sending || sendBlocked) ? null : onSend,
              tooltip: sendBlocked
                  ? "Send unavailable — this chat didn't load"
                  : 'Send message',
              constraints: const BoxConstraints.tightFor(width: 48, height: 48),
              icon: const LindaIcon('send', size: 21, color: Colors.white),
            ),
          ),
        ],
      ),
    );
  }
}

/// Screenshot fetches are cached by URL so step cards don't refetch on
/// every rebuild (the steps sheet rebuilds on each poll). Bounded:
/// each step's shot URL is unique, so an unbounded cache retained
/// every screenshot's bytes for the whole session. A failed fetch
/// is evicted so a later rebuild can retry it.
final Map<String, Future<Uint8List?>> _shotFutures = {};

Future<Uint8List?> _shotFuture(ApiClient api, String shot) {
  final existing = _shotFutures[shot];
  if (existing != null) return existing;
  if (_shotFutures.length >= 24) {
    _shotFutures.remove(_shotFutures.keys.first);
  }
  final future = api.fetchShot(shot).then((bytes) {
    if (bytes == null) _shotFutures.remove(shot);
    return bytes;
  });
  _shotFutures[shot] = future;
  return future;
}

/// In-chat browser panel — mirrors the PWA: the agent's browser
/// lives inside the chat. The inline card is a live preview with
/// three actions: "Open browser" (the full-screen browser view),
/// "Stop task", and "Take control" / "Give back to Linda". There
/// is deliberately NO Screenshot button, NO Bookmark button and NO
/// Type/Send/Enter row: in control mode the user taps and types
/// directly in the full-screen page (see _BrowserFullScreen).
/// Polls /browser/state every second and refreshes the frame
/// ~700ms while open. Coordinates map onto the browser's
/// 1280x800 viewport.
class _BrowserPanel extends StatefulWidget {
  const _BrowserPanel({required this.api, this.active = true});

  final ApiClient api;

  /// Poll only while the Chat tab is visible (the PWA pauses its
  /// browser polling while hidden too — 1 state poll/sec forever
  /// on other tabs is pure waste).
  final bool active;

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
  // One state poll / one frame fetch at a time: on a slow connection
  // either can outlast its tick (1s / 700ms), and overlapping calls
  // resolve out of order — flashing an older frame over a newer one
  // — while piling up requests. A skipped tick is covered by the
  // next one (same guard as the PWA's frame fetch).
  bool _pollingState = false;
  bool _fetchingFrame = false;
  bool _stopping = false;
  bool _togglingControl = false;
  bool _fullScreenOpen = false;

  bool get _controlled => _state?.userControlled ?? false;
  bool get _open => _state?.open ?? false;
  bool get _shouldPoll => widget.active && !_fullScreenOpen;

  @override
  void initState() {
    super.initState();
    _syncPolling();
  }

  @override
  void didUpdateWidget(_BrowserPanel oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (widget.active != oldWidget.active) _syncPolling();
  }

  void _syncPolling() {
    _stateTimer?.cancel();
    _frameTimer?.cancel();
    _stateTimer = null;
    _frameTimer = null;
    if (!_shouldPoll) return;
    unawaited(_pollState());
    _stateTimer = Timer.periodic(
      const Duration(seconds: 1),
      (_) => unawaited(_pollState()),
    );
    _frameTimer = Timer.periodic(const Duration(milliseconds: 700), (_) {
      if (_open) unawaited(_fetchFrame());
    });
  }

  @override
  void dispose() {
    _stateTimer?.cancel();
    _frameTimer?.cancel();
    super.dispose();
  }

  Future<void> _pollState() async {
    if (_pollingState) return;
    _pollingState = true;
    try {
      final s = await widget.api.browserState();
      if (!mounted || s == null) return;
      setState(() => _state = s);
      if (s.open && _frame == null) unawaited(_fetchFrame());
    } finally {
      _pollingState = false;
    }
  }

  Future<void> _fetchFrame() async {
    if (_fetchingFrame) return;
    _fetchingFrame = true;
    try {
      final bytes = await widget.api.fetchShot(
        '/browser/shot?t=${DateTime.now().millisecondsSinceEpoch}',
      );
      if (!mounted || bytes == null) return;
      setState(() => _frame = bytes);
    } finally {
      _fetchingFrame = false;
    }
  }

  void _applyState(BrowserState? s) {
    if (!mounted || s == null) return;
    setState(() => _state = s);
    unawaited(_fetchFrame());
  }

  Future<void> _toggleControl() async {
    if (_togglingControl) return; // a double tap sent take+take
    _togglingControl = true;
    try {
      final s = await widget.api.browserControl(
        _controlled ? 'release' : 'take',
      );
      if (!mounted) return;
      if (s == null) {
        ScaffoldMessenger.of(context).showSnackBar(
          const SnackBar(
            content: Text(
              "Couldn't change browser control — check the connection and try again.",
            ),
            backgroundColor: LindaTheme.danger,
          ),
        );
        return;
      }
      _applyState(s);
    } finally {
      _togglingControl = false;
    }
  }

  /// "Stop task": ask the server to stop the running task.
  Future<void> _stopTask() async {
    if (_stopping) return;
    setState(() => _stopping = true);
    final res = await widget.api.browserStop();
    if (!mounted) return;
    setState(() => _stopping = false);
    final message =
        (res?['message'] as String?) ??
        "The stop request didn't reach the server — try again.";
    ScaffoldMessenger.of(context).showSnackBar(
      SnackBar(
        content: Text(message),
        backgroundColor: res?['ok'] == true ? null : LindaTheme.danger,
      ),
    );
  }

  /// "Open browser": the full-screen browser view (tabs, address
  /// bar, tap-to-click + direct typing in control mode).
  Future<void> _openBrowser() async {
    _fullScreenOpen = true;
    _syncPolling(); // the full-screen view polls; don't double-poll
    await Navigator.of(context).push<void>(
      MaterialPageRoute(
        fullscreenDialog: true,
        builder: (context) => _BrowserFullScreen(
          api: widget.api,
          initialState: _state,
          initialFrame: _frame,
        ),
      ),
    );
    _fullScreenOpen = false;
    if (!mounted) return;
    _syncPolling();
  }

  @override
  Widget build(BuildContext context) {
    final state = _state;
    if (state == null || !state.open) return const SizedBox.shrink();
    final controlled = state.userControlled;
    return Container(
      margin: const EdgeInsets.fromLTRB(12, 0, 12, 8),
      decoration: LindaTheme.glassDecoration(
        context,
        radius: 18,
        accentBorder: controlled,
      ),
      clipBehavior: Clip.antiAlias,
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Padding(
            padding: const EdgeInsets.fromLTRB(12, 9, 12, 6),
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
                      fontWeight: FontWeight.w700,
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
            padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 5),
            decoration: BoxDecoration(
              color: LindaTheme.isDark(context)
                  ? const Color(0x8C1B2340)
                  : const Color(0x8CFFFFFF),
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
          // Live preview — tap to open the full-screen browser.
          LayoutBuilder(
            builder: (context, constraints) {
              final w = constraints.maxWidth;
              final h = w * _viewportH / _viewportW;
              return GestureDetector(
                onTap: () => unawaited(_openBrowser()),
                child: SizedBox(
                  width: w,
                  height: h,
                  child: _frame == null
                      ? const Center(child: CircularProgressIndicator())
                      : Image.memory(
                          _frame!,
                          fit: BoxFit.fill,
                          gaplessPlayback: true,
                        ),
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
                    onPressed: _stopping ? null : () => unawaited(_stopTask()),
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
                      backgroundColor: controlled
                          ? LindaTheme.green
                          : LindaTheme.accent,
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
              ],
            ),
          ),
          if (controlled)
            Padding(
              padding: const EdgeInsets.fromLTRB(12, 0, 12, 11),
              child: Text(
                'You have control — open the browser to tap and type '
                'directly in the page.',
                style: TextStyle(
                  fontSize: 11.5,
                  color: LindaTheme.mutedFor(context),
                ),
              ),
            ),
        ],
      ),
    );
  }
}

/// Full-screen browser view: tab bar (switch / close / + new tab),
/// back / forward / reload, an address bar that is editable in
/// control mode, the live page, and Take control / Give back to
/// Linda pinned at the bottom. Minimize (top corner) returns to
/// the chat — the browser itself stays open on the server.
///
/// Direct typing approach: there is no Type/Send/Enter row. In
/// control mode a hidden (invisible, 1px) text field holds the
/// keyboard focus; tapping the page forwards the click AND focuses
/// that field, so the phone keyboard types "into the page". Each
/// change is diffed against the previous buffer: added text is
/// forwarded as {type: type}, deletions as Backspace keys, and
/// the keyboard's send/enter action as an Enter key. Inputs are
/// queued in order so fast typing cannot arrive reordered.
class _BrowserFullScreen extends StatefulWidget {
  const _BrowserFullScreen({
    required this.api,
    required this.initialState,
    required this.initialFrame,
  });

  final ApiClient api;
  final BrowserState? initialState;
  final Uint8List? initialFrame;

  @override
  State<_BrowserFullScreen> createState() => _BrowserFullScreenState();
}

class _BrowserFullScreenState extends State<_BrowserFullScreen> {
  static const double _viewportW = 1280;
  static const double _viewportH = 800;

  BrowserState? _state;
  Uint8List? _frame;
  Timer? _stateTimer;
  Timer? _frameTimer;
  bool _pollingState = false;
  bool _fetchingFrame = false;
  bool _stopping = false;
  bool _togglingControl = false;

  final TextEditingController _addressCtrl = TextEditingController();
  final FocusNode _addressFocus = FocusNode();

  // Hidden keyboard-capture field (see class doc).
  final TextEditingController _hiddenCtrl = TextEditingController();
  final FocusNode _hiddenFocus = FocusNode();
  String _typedPrev = '';
  bool _resettingTyped = false;

  // Scroll forwarding: accumulate drag distance, send debounced.
  double _scrollAccum = 0;
  Timer? _scrollTimer;

  // Inputs run one after another, in the order the user made them.
  Future<void> _inputChain = Future<void>.value();

  bool get _controlled => _state?.userControlled ?? false;
  bool get _open => _state?.open ?? false;

  @override
  void initState() {
    super.initState();
    _state = widget.initialState;
    _frame = widget.initialFrame;
    _addressCtrl.text = _state?.url ?? '';
    unawaited(_pollState());
    if (_open) unawaited(_fetchFrame());
    _stateTimer = Timer.periodic(
      const Duration(seconds: 1),
      (_) => unawaited(_pollState()),
    );
    _frameTimer = Timer.periodic(const Duration(milliseconds: 700), (_) {
      if (_open) unawaited(_fetchFrame());
    });
    if (_controlled) {
      WidgetsBinding.instance.addPostFrameCallback((_) {
        if (mounted) _hiddenFocus.requestFocus();
      });
    }
  }

  @override
  void dispose() {
    _stateTimer?.cancel();
    _frameTimer?.cancel();
    _scrollTimer?.cancel();
    _addressCtrl.dispose();
    _addressFocus.dispose();
    _hiddenCtrl.dispose();
    _hiddenFocus.dispose();
    super.dispose();
  }

  void _applyState(BrowserState? s) {
    if (!mounted || s == null) return;
    setState(() => _state = s);
    // Keep the address bar in sync while the user is not editing it.
    if (!_addressFocus.hasFocus && _addressCtrl.text != s.url) {
      _addressCtrl.text = s.url;
    }
    if (s.open) unawaited(_fetchFrame());
  }

  Future<void> _pollState() async {
    if (_pollingState) return;
    _pollingState = true;
    try {
      _applyState(await widget.api.browserState());
    } finally {
      _pollingState = false;
    }
  }

  Future<void> _fetchFrame() async {
    if (_fetchingFrame) return;
    _fetchingFrame = true;
    try {
      final bytes = await widget.api.fetchShot(
        '/browser/shot?t=${DateTime.now().millisecondsSinceEpoch}',
      );
      if (!mounted || bytes == null) return;
      setState(() => _frame = bytes);
    } finally {
      _fetchingFrame = false;
    }
  }

  /// Queue one /browser/input call after the previous ones, so a
  /// click, then typing, then Enter land in that order.
  void _sendInput(Map<String, dynamic> input) {
    _inputChain = _inputChain.then((_) async {
      _applyState(await widget.api.browserInput(input));
    });
    unawaited(_inputChain);
  }

  Future<void> _toggleControl() async {
    if (_togglingControl) return;
    _togglingControl = true;
    try {
      final taking = !_controlled;
      final s = await widget.api.browserControl(taking ? 'take' : 'release');
      if (!mounted) return;
      if (s == null) {
        ScaffoldMessenger.of(context).showSnackBar(
          const SnackBar(
            content: Text(
              "Couldn't change browser control — check the connection and try again.",
            ),
            backgroundColor: LindaTheme.danger,
          ),
        );
        return;
      }
      _applyState(s);
      if (taking && (_state?.userControlled ?? false)) {
        _hiddenFocus.requestFocus();
      } else if (!taking) {
        _hiddenFocus.unfocus();
        _addressFocus.unfocus();
      }
    } finally {
      _togglingControl = false;
    }
  }

  Future<void> _stopTask() async {
    if (_stopping) return;
    setState(() => _stopping = true);
    final res = await widget.api.browserStop();
    if (!mounted) return;
    setState(() => _stopping = false);
    final message =
        (res?['message'] as String?) ??
        "The stop request didn't reach the server — try again.";
    ScaffoldMessenger.of(context).showSnackBar(
      SnackBar(
        content: Text(message),
        backgroundColor: res?['ok'] == true ? null : LindaTheme.danger,
      ),
    );
  }

  void _onTapPage(TapDownDetails details, Size size) {
    if (!_controlled) {
      ScaffoldMessenger.of(context).showSnackBar(
        const SnackBar(
          content: Text(
            'Linda is browsing — tap Take control to tap and type '
            'in the page yourself.',
          ),
        ),
      );
      return;
    }
    if (size.width == 0 || size.height == 0) return;
    final x = (details.localPosition.dx / size.width * _viewportW).clamp(
      0.0,
      _viewportW,
    );
    final y = (details.localPosition.dy / size.height * _viewportH).clamp(
      0.0,
      _viewportH,
    );
    _sendInput({'type': 'click', 'x': x, 'y': y});
    // The same tap brings up the keyboard for direct typing.
    _hiddenFocus.requestFocus();
  }

  void _onDragPage(DragUpdateDetails details) {
    if (!_controlled) return;
    // Dragging up scrolls the page down (positive dy), like a
    // finger swipe on a real browser.
    _scrollAccum += -details.delta.dy * 2;
    _scrollTimer?.cancel();
    _scrollTimer = Timer(const Duration(milliseconds: 120), () {
      final dy = _scrollAccum;
      _scrollAccum = 0;
      if (dy != 0 && _controlled) {
        _sendInput({'type': 'scroll', 'dy': dy});
      }
    });
  }

  /// Diff the hidden field against its previous buffer and forward
  /// the change into the page (see class doc).
  void _onTyped(String value) {
    if (_resettingTyped || !_controlled) return;
    final prev = _typedPrev;
    if (value.length > prev.length && value.startsWith(prev)) {
      final added = value.substring(prev.length);
      final parts = added.split('\n');
      for (var i = 0; i < parts.length; i++) {
        if (parts[i].isNotEmpty) {
          _sendInput({'type': 'type', 'text': parts[i]});
        }
        if (i < parts.length - 1) {
          _sendInput({'type': 'key', 'key': 'Enter'});
        }
      }
    } else if (value.length < prev.length && prev.startsWith(value)) {
      // Count characters (runes), not UTF-16 units: deleting one
      // emoji used to send two Backspaces and eat the character
      // before it in the page.
      final deleted = prev.runes.length - value.runes.length;
      for (var i = 0; i < deleted; i++) {
        _sendInput({'type': 'key', 'key': 'Backspace'});
      }
    } else if (value != prev) {
      // Autocorrect / paste-over: erase the old buffer, type the new.
      for (var i = 0; i < prev.runes.length; i++) {
        _sendInput({'type': 'key', 'key': 'Backspace'});
      }
      if (value.isNotEmpty) _sendInput({'type': 'type', 'text': value});
    }
    _typedPrev = value;
    if (value.length > 240) {
      // Keep the hidden buffer short; the page already has the text.
      _resettingTyped = true;
      _hiddenCtrl.clear();
      _typedPrev = '';
      _resettingTyped = false;
    }
  }

  void _onTypedSubmitted(String _) {
    if (!_controlled) return;
    _sendInput({'type': 'key', 'key': 'Enter'});
    _resettingTyped = true;
    _hiddenCtrl.clear();
    _typedPrev = '';
    _resettingTyped = false;
    _hiddenFocus.requestFocus();
  }

  void _navigate(String address) {
    final text = address.trim();
    if (!_controlled || text.isEmpty) return;
    _sendInput({'type': 'navigate', 'text': text});
    _addressFocus.unfocus();
    _hiddenFocus.requestFocus();
  }

  Widget _navButton({
    required Widget icon,
    required String tooltip,
    required VoidCallback? onPressed,
  }) {
    return IconButton(
      icon: icon,
      tooltip: tooltip,
      onPressed: onPressed,
      visualDensity: VisualDensity.compact,
    );
  }

  Widget _tabBar(BuildContext context) {
    final state = _state;
    final tabs = state?.tabs ?? const <BrowserTab>[];
    return SizedBox(
      height: 40,
      child: Row(
        children: [
          Expanded(
            child: tabs.isEmpty
                ? Align(
                    alignment: Alignment.centerLeft,
                    child: _tabChip(
                      context,
                      label: (state?.title.isNotEmpty ?? false)
                          ? state!.title
                          : 'Browser',
                      active: true,
                      onTap: null,
                      onClose: null,
                    ),
                  )
                : ListView.separated(
                    scrollDirection: Axis.horizontal,
                    padding: const EdgeInsets.symmetric(horizontal: 2),
                    itemCount: tabs.length,
                    separatorBuilder: (context, i) => const SizedBox(width: 6),
                    itemBuilder: (context, i) {
                      final tab = tabs[i];
                      final active =
                          tab.active ||
                          (state?.activeTabId != null &&
                              tab.id == state!.activeTabId);
                      return _tabChip(
                        context,
                        label: tab.label,
                        active: active,
                        onTap: _controlled && !active
                            ? () => _sendInput({
                                'type': 'switch_tab',
                                'tab_id': tab.rawId,
                              })
                            : null,
                        onClose: _controlled && tabs.length > 1
                            ? () => _sendInput({
                                'type': 'close_tab',
                                'tab_id': tab.rawId,
                              })
                            : null,
                      );
                    },
                  ),
          ),
          const SizedBox(width: 6),
          Container(
            decoration: LindaTheme.glassDecoration(context, radius: 999),
            child: IconButton(
              icon: const LindaIcon('plus', size: 18),
              tooltip: 'New tab',
              visualDensity: VisualDensity.compact,
              onPressed: _controlled
                  ? () => _sendInput({'type': 'new_tab'})
                  : null,
            ),
          ),
        ],
      ),
    );
  }

  Widget _tabChip(
    BuildContext context, {
    required String label,
    required bool active,
    required VoidCallback? onTap,
    required VoidCallback? onClose,
  }) {
    return Container(
      constraints: const BoxConstraints(maxWidth: 170),
      decoration: BoxDecoration(
        gradient: active ? LindaTheme.userBubbleGradient : null,
        color: active ? null : LindaTheme.glassStrongFor(context),
        borderRadius: BorderRadius.circular(12),
        border: Border.all(
          color: active ? Colors.transparent : LindaTheme.borderFor(context),
          width: 0.75,
        ),
        boxShadow: LindaTheme.glassShadow(context),
      ),
      child: InkWell(
        onTap: onTap,
        borderRadius: BorderRadius.circular(12),
        child: Padding(
          padding: EdgeInsets.fromLTRB(11, 8, onClose == null ? 11 : 4, 8),
          child: Row(
            mainAxisSize: MainAxisSize.min,
            children: [
              Flexible(
                child: Text(
                  label,
                  maxLines: 1,
                  overflow: TextOverflow.ellipsis,
                  style: TextStyle(
                    fontSize: 12,
                    fontWeight: FontWeight.w600,
                    color: active ? Colors.white : LindaTheme.textFor(context),
                  ),
                ),
              ),
              if (onClose != null)
                InkWell(
                  onTap: onClose,
                  customBorder: const CircleBorder(),
                  child: Padding(
                    padding: const EdgeInsets.all(3),
                    child: LindaIcon(
                      'close',
                      size: 12,
                      color: active
                          ? Colors.white
                          : LindaTheme.mutedFor(context),
                    ),
                  ),
                ),
            ],
          ),
        ),
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    final state = _state;
    final controlled = _controlled;
    return Scaffold(
      backgroundColor: Colors.transparent,
      body: LindaBackground(
        child: SafeArea(
          child: Column(
            children: [
              // Header: title + status, minimize in the top corner.
              Padding(
                padding: const EdgeInsets.fromLTRB(14, 10, 8, 4),
                child: Row(
                  children: [
                    const LindaLogo(size: 30),
                    const SizedBox(width: 9),
                    Expanded(
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        mainAxisSize: MainAxisSize.min,
                        children: [
                          const Text(
                            'Browser',
                            style: TextStyle(
                              fontSize: 16,
                              fontWeight: FontWeight.w800,
                              letterSpacing: -0.2,
                            ),
                          ),
                          Text(
                            controlled
                                ? 'You have control'
                                : 'Linda is browsing…',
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
                      decoration: LindaTheme.glassDecoration(
                        context,
                        radius: 999,
                      ),
                      child: IconButton(
                        icon: const LindaIcon('close', size: 18),
                        tooltip: 'Minimize',
                        onPressed: () => Navigator.of(context).pop(),
                      ),
                    ),
                  ],
                ),
              ),
              Padding(
                padding: const EdgeInsets.fromLTRB(12, 4, 12, 8),
                child: _tabBar(context),
              ),
              // Back / forward / reload + address bar (editable in
              // control mode only).
              Padding(
                padding: const EdgeInsets.fromLTRB(6, 0, 12, 10),
                child: Row(
                  children: [
                    _navButton(
                      // Custom chevron rotated to point left/right.
                      icon: Transform.rotate(
                        angle: 1.5707963,
                        child: LindaIcon(
                          'chevron_down',
                          size: 20,
                          color: controlled
                              ? null
                              : LindaTheme.mutedFor(context),
                        ),
                      ),
                      tooltip: 'Back',
                      onPressed: controlled
                          ? () => _sendInput({'type': 'back'})
                          : null,
                    ),
                    _navButton(
                      icon: Transform.rotate(
                        angle: -1.5707963,
                        child: LindaIcon(
                          'chevron_down',
                          size: 20,
                          color: controlled
                              ? null
                              : LindaTheme.mutedFor(context),
                        ),
                      ),
                      tooltip: 'Forward',
                      onPressed: controlled
                          ? () => _sendInput({'type': 'forward'})
                          : null,
                    ),
                    _navButton(
                      icon: LindaIcon(
                        'refresh',
                        size: 19,
                        color: controlled ? null : LindaTheme.mutedFor(context),
                      ),
                      tooltip: 'Reload',
                      onPressed: controlled
                          ? () => _sendInput({'type': 'reload'})
                          : null,
                    ),
                    Expanded(
                      child: TextField(
                        controller: _addressCtrl,
                        focusNode: _addressFocus,
                        readOnly: !controlled,
                        keyboardType: TextInputType.url,
                        autocorrect: false,
                        enableSuggestions: false,
                        textInputAction: TextInputAction.go,
                        style: const TextStyle(fontSize: 13),
                        decoration: InputDecoration(
                          hintText: controlled
                              ? 'Type an address, then Go…'
                              : 'Take control to type an address',
                          isDense: true,
                          border: OutlineInputBorder(
                            borderRadius: BorderRadius.circular(999),
                          ),
                          enabledBorder: OutlineInputBorder(
                            borderRadius: BorderRadius.circular(999),
                            borderSide: BorderSide(
                              color: LindaTheme.fieldBorderFor(context),
                            ),
                          ),
                          focusedBorder: OutlineInputBorder(
                            borderRadius: BorderRadius.circular(999),
                            borderSide: const BorderSide(
                              color: LindaTheme.accent,
                              width: 1.5,
                            ),
                          ),
                          contentPadding: const EdgeInsets.symmetric(
                            horizontal: 14,
                            vertical: 10,
                          ),
                        ),
                        onSubmitted: _navigate,
                      ),
                    ),
                  ],
                ),
              ),
              // The live page. Tap = click (control mode), drag =
              // scroll. The hidden typing field sits under it.
              Expanded(
                child: Padding(
                  padding: const EdgeInsets.symmetric(horizontal: 12),
                  child: Center(
                    child: state == null || !state.open
                        ? Text(
                            'The browser is not open right now.',
                            style: TextStyle(
                              color: LindaTheme.mutedFor(context),
                            ),
                            textAlign: TextAlign.center,
                          )
                        : AspectRatio(
                            aspectRatio: _viewportW / _viewportH,
                            child: LayoutBuilder(
                              builder: (context, constraints) {
                                final size = Size(
                                  constraints.maxWidth,
                                  constraints.maxHeight,
                                );
                                return GestureDetector(
                                  onTapDown: (d) => _onTapPage(d, size),
                                  onVerticalDragUpdate: _onDragPage,
                                  child: Container(
                                    decoration: BoxDecoration(
                                      borderRadius: BorderRadius.circular(16),
                                      border: Border.all(
                                        color: controlled
                                            ? LindaTheme.accent
                                            : LindaTheme.borderFor(context),
                                        width: controlled ? 1.5 : 0.75,
                                      ),
                                      boxShadow: LindaTheme.glassShadow(
                                        context,
                                      ),
                                    ),
                                    clipBehavior: Clip.antiAlias,
                                    child: _frame == null
                                        ? const Center(
                                            child: CircularProgressIndicator(),
                                          )
                                        : Image.memory(
                                            _frame!,
                                            fit: BoxFit.fill,
                                            gaplessPlayback: true,
                                          ),
                                  ),
                                );
                              },
                            ),
                          ),
                  ),
                ),
              ),
              // Hidden keyboard-capture field for direct typing.
              SizedBox(
                height: 1,
                child: Opacity(
                  opacity: 0,
                  child: TextField(
                    controller: _hiddenCtrl,
                    focusNode: _hiddenFocus,
                    autocorrect: false,
                    enableSuggestions: false,
                    textInputAction: TextInputAction.send,
                    decoration: const InputDecoration(
                      border: InputBorder.none,
                      isDense: true,
                    ),
                    onChanged: _onTyped,
                    onSubmitted: _onTypedSubmitted,
                  ),
                ),
              ),
              if (controlled)
                Padding(
                  padding: const EdgeInsets.fromLTRB(14, 6, 14, 0),
                  child: Text(
                    'Tap the page to click, then just type — your '
                    'keyboard types into the page. Drag to scroll.',
                    style: TextStyle(
                      fontSize: 11.5,
                      color: LindaTheme.mutedFor(context),
                    ),
                    textAlign: TextAlign.center,
                  ),
                ),
              // Bottom bar: Stop task + Take control / Give back.
              Padding(
                padding: const EdgeInsets.fromLTRB(12, 10, 12, 12),
                child: Row(
                  children: [
                    OutlinedButton(
                      onPressed: _stopping
                          ? null
                          : () => unawaited(_stopTask()),
                      style: OutlinedButton.styleFrom(
                        foregroundColor: LindaTheme.danger,
                        side: const BorderSide(color: LindaTheme.danger),
                        padding: const EdgeInsets.symmetric(
                          horizontal: 14,
                          vertical: 13,
                        ),
                      ),
                      child: Text(_stopping ? '…' : 'Stop task'),
                    ),
                    const SizedBox(width: 8),
                    if (controlled) ...[
                      OutlinedButton(
                        onPressed: () {
                          if (_hiddenFocus.hasFocus) {
                            _hiddenFocus.unfocus();
                          } else {
                            _hiddenFocus.requestFocus();
                          }
                        },
                        style: OutlinedButton.styleFrom(
                          padding: const EdgeInsets.symmetric(
                            horizontal: 14,
                            vertical: 13,
                          ),
                        ),
                        child: const Text('Keyboard'),
                      ),
                      const SizedBox(width: 8),
                    ],
                    Expanded(
                      child: FilledButton(
                        onPressed: () => unawaited(_toggleControl()),
                        style: FilledButton.styleFrom(
                          backgroundColor: controlled
                              ? LindaTheme.green
                              : LindaTheme.accent,
                          padding: const EdgeInsets.symmetric(vertical: 14),
                        ),
                        child: Text(
                          controlled ? 'Give back to Linda' : 'Take control',
                          style: const TextStyle(
                            fontSize: 15,
                            fontWeight: FontWeight.w700,
                          ),
                        ),
                      ),
                    ),
                  ],
                ),
              ),
            ],
          ),
        ),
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
                      ? const Color(0xFF1B2340)
                      : const Color(0xFFF1F5FF),
                  borderRadius: BorderRadius.circular(8),
                  border: Border.all(
                    color: LindaTheme.isDark(context)
                        ? LindaTheme.darkBorder
                        : const Color(0xFFE0E7FF),
                  ),
                ),
                child: Text(step.result, style: const TextStyle(fontSize: 12)),
              ),
            ],
            // Live view: browser steps show what the agent's browser sees.
            if (shot != null && shot.isNotEmpty) ...[
              const SizedBox(height: 8),
              FutureBuilder<Uint8List?>(
                future: _shotFuture(api, shot),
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
