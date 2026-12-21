import 'dart:async';
import 'dart:convert';

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:linda/api.dart';
import 'package:linda/screens/chat_screen.dart';
import 'package:linda/screens/settings_screen.dart';
import 'package:linda/screens/tasks_screen.dart';
import 'package:linda/storage.dart';
import 'package:linda/theme.dart';

final _png = base64Decode(
  'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8Xw8AAwMCAO+ip1sAAAAASUVORK5CYII=',
);

LindaTask _task({
  String status = 'done',
  String? result = 'All done.',
  String? error,
  List<TaskStep> steps = const [],
}) => LindaTask(
  id: 't1',
  message: 'hi',
  status: status,
  steps: steps,
  result: result,
  error: error,
  createdAt: '',
  pendingApproval: null,
);

class _FakeChatApi extends ApiClient {
  _FakeChatApi()
    : super(ServerConfig(baseUrl: 'http://127.0.0.1:8000', apiToken: ''));

  int startCalls = 0;
  Completer<(String, int?)>? startCompleter;
  Future<LindaTask> Function(String)? onGetTask;
  List<Conversation> conversations = [];
  Completer<List<Conversation>>? searchCompleter;
  bool historyThrows = false;
  List<MessagingPending> pending = [];
  BrowserState? browser;
  BrowserState? controlResult;
  final List<Map<String, dynamic>> inputs = [];

  @override
  Future<(String, int?)> startChat(
    String message, {
    int? conversationId,
    bool newConversation = false,
    String mode = 'queue',
  }) {
    startCalls++;
    return startCompleter?.future ?? Future.value(('t1', 1));
  }

  @override
  Future<LindaTask> getTask(String taskId) =>
      onGetTask?.call(taskId) ?? Future.value(_task());

  @override
  Future<List<Conversation>> getConversations() async => conversations;

  @override
  Future<List<Conversation>> searchConversations(String query) =>
      searchCompleter?.future ?? Future.value(conversations);

  @override
  Future<(List<ChatHistoryMessage>, int?)> getChatHistory({
    int? conversationId,
  }) async {
    if (historyThrows) throw ApiException("Can't reach the server.");
    return (<ChatHistoryMessage>[], conversationId);
  }

  @override
  Future<List<MessagingPending>> getMessagingPending() async => pending;

  @override
  Future<BrowserState?> browserState() async => browser;

  @override
  Future<BrowserState?> browserControl(String action) async => controlResult;

  @override
  Future<Uint8List?> fetchShot(String path) async => _png;

  @override
  Future<BrowserState?> browserInput(Map<String, dynamic> input) async {
    inputs.add(input);
    return browser;
  }
}

Future<void> _mockStorage() async {
  TestDefaultBinaryMessengerBinding.instance.defaultBinaryMessenger
      .setMockMethodCallHandler(
        const MethodChannel('plugins.it_nomads.com/flutter_secure_storage'),
        (call) async => null,
      );
}

Future<void> _pumpChat(WidgetTester tester, _FakeChatApi api) async {
  tester.view.physicalSize = const Size(800, 1600);
  tester.view.devicePixelRatio = 1.0;
  addTearDown(tester.view.resetPhysicalSize);
  addTearDown(tester.view.resetDevicePixelRatio);
  await _mockStorage();
  await tester.pumpWidget(
    MaterialApp(
      home: Scaffold(
        body: ChatScreen(api: api, onAuthError: () {}),
      ),
    ),
  );
  await tester.pump();
  await tester.pump(const Duration(milliseconds: 50));
}

Future<void> _dispose(WidgetTester tester) async {
  await tester.pumpWidget(const SizedBox());
  await tester.pump();
}

Future<void> _send(WidgetTester tester, String text) async {
  await tester.enterText(find.byType(TextField).last, text);
  await tester.pump();
  await tester.tap(
    find.byWidgetPredicate((w) => w is LindaIcon && w.name == 'send'),
  );
  await tester.pump();
  await tester.pump(const Duration(milliseconds: 50));
}

void main() {
  testWidgets('new chat is blocked while a send is still starting', (
    tester,
  ) async {
    final api = _FakeChatApi()..startCompleter = Completer<(String, int?)>();
    await _pumpChat(tester, api);
    await _send(tester, 'hello task');
    expect(find.text('hello task'), findsOneWidget);

    // The task has not started yet (no task id) — switching away now
    // used to clear the transcript and lose the reply.
    await tester.tap(find.text('New chat'));
    await tester.pump();
    expect(find.text('hello task'), findsOneWidget);

    api.startCompleter!.complete(('t1', 1));
    await tester.pump(const Duration(milliseconds: 100));
    expect(find.text('All done.'), findsOneWidget);
    await _dispose(tester);
  });

  testWidgets('a 404 task poll finishes with an error, not forever', (
    tester,
  ) async {
    final api = _FakeChatApi()
      ..onGetTask = (_) async =>
          throw ApiException('not found', statusCode: 404);
    await _pumpChat(tester, api);
    await _send(tester, 'do it');
    await tester.pump(const Duration(milliseconds: 100));
    expect(find.textContaining('lost'), findsOneWidget);
    expect(find.text('Working…'), findsNothing);
    await _dispose(tester);
  });

  testWidgets('error reply has a Retry that resends the message', (
    tester,
  ) async {
    var calls = 0;
    final api = _FakeChatApi()
      ..onGetTask = (_) async {
        calls++;
        return calls == 1
            ? _task(status: 'error', result: null, error: 'boom')
            : _task();
      };
    await _pumpChat(tester, api);
    await _send(tester, 'try me');
    await tester.pump(const Duration(milliseconds: 100));
    expect(find.textContaining('Error: boom'), findsOneWidget);
    expect(find.byTooltip('Retry'), findsOneWidget);

    await tester.tap(find.byTooltip('Retry'));
    await tester.pump(const Duration(milliseconds: 100));
    expect(api.startCalls, 2);
    expect(find.text('All done.'), findsOneWidget);
    await _dispose(tester);
  });

  testWidgets('chat search completing after sheet closes does not crash', (
    tester,
  ) async {
    final api = _FakeChatApi()
      ..conversations = [
        Conversation(
          id: 1,
          title: 'Alpha chat',
          createdAt: '',
          updatedAt: '',
          messageCount: 2,
        ),
      ]
      ..searchCompleter = Completer<List<Conversation>>();
    await _pumpChat(tester, api);
    await tester.tap(find.text('Chat history'));
    await tester.pump(const Duration(milliseconds: 400));
    final searchField = find.byWidgetPredicate(
      (w) => w is TextField && w.decoration?.hintText == 'Search chats…',
    );
    await tester.enterText(searchField, 'alp');
    await tester.pump(const Duration(milliseconds: 350)); // debounce fires
    await tester.tap(find.byTooltip('Close'));
    await tester.pump(const Duration(milliseconds: 500)); // sheet gone
    api.searchCompleter!.complete(api.conversations);
    await tester.pump(const Duration(milliseconds: 100));
    expect(tester.takeException(), isNull);
    await _dispose(tester);
  });

  testWidgets('live steps sheet keeps updating while open', (tester) async {
    var stepCount = 1;
    final api = _FakeChatApi()
      ..onGetTask = (_) async => _task(
        status: 'running',
        result: null,
        steps: [
          TaskStep(n: 1, action: 'First step', thought: '', result: ''),
          if (stepCount > 1)
            TaskStep(n: 2, action: 'Second step', thought: '', result: ''),
        ],
      );
    await _pumpChat(tester, api);
    await _send(tester, 'work');
    await tester.pump(const Duration(milliseconds: 100));
    await tester.tap(find.textContaining('Live steps'));
    await tester.pump(const Duration(milliseconds: 400));
    expect(find.textContaining('#1 First step'), findsOneWidget);

    stepCount = 2;
    await tester.pump(const Duration(seconds: 2));
    expect(find.textContaining('#2 Second step'), findsOneWidget);
    await _dispose(tester);
  });

  testWidgets('opening a chat whose history fails says so', (tester) async {
    final api = _FakeChatApi()
      ..conversations = [
        Conversation(
          id: 7,
          title: 'Alpha chat',
          createdAt: '',
          updatedAt: '',
          messageCount: 2,
        ),
      ]
      ..historyThrows = true;
    await _pumpChat(tester, api);
    await tester.tap(find.text('Chat history'));
    await tester.pump(const Duration(milliseconds: 400));
    await tester.ensureVisible(find.byType(ListTile));
    await tester.pump(const Duration(milliseconds: 100));
    await tester.tap(find.byType(ListTile));
    await tester.pump(const Duration(milliseconds: 100));
    await tester.pump(const Duration(milliseconds: 500));
    expect(find.textContaining("Couldn't load this chat"), findsOneWidget);
    await _dispose(tester);
  });

  testWidgets('secure card state is not carried to the other platform', (
    tester,
  ) async {
    final api = _FakeChatApi()
      ..pending = [
        MessagingPending(platform: 'whatsapp', fields: ['token']),
        MessagingPending(platform: 'instagram', fields: ['token']),
      ];
    await _pumpChat(tester, api);
    await tester.pump(const Duration(milliseconds: 100));
    expect(find.textContaining('WhatsApp setup'), findsOneWidget);
    expect(find.textContaining('Instagram setup'), findsOneWidget);

    await tester.enterText(find.byType(TextField).first, 'wa-secret');
    await tester.pump();
    await tester.tap(find.byTooltip('Close').first); // dismiss WhatsApp
    await tester.pump(const Duration(milliseconds: 100));
    expect(find.textContaining('WhatsApp setup'), findsNothing);
    // The Instagram token field must start empty.
    final field = tester.widget<TextField>(find.byType(TextField).first);
    expect(field.controller?.text, isEmpty);
    await _dispose(tester);
  });

  testWidgets('take control failure is reported, not silent', (tester) async {
    final api = _FakeChatApi()
      ..browser = BrowserState(
        open: true,
        url: 'https://example.com/',
        title: 'Example',
        userControlled: false,
      )
      ..controlResult = null;
    await _pumpChat(tester, api);
    await tester.pump(const Duration(milliseconds: 100));
    await tester.tap(find.text('Take control'));
    await tester.pump(const Duration(milliseconds: 300));
    expect(
      find.textContaining("Couldn't change browser control"),
      findsOneWidget,
    );
    await _dispose(tester);
  });

  testWidgets('deleting one emoji sends one Backspace', (tester) async {
    final api = _FakeChatApi()
      ..browser = BrowserState(
        open: true,
        url: 'https://example.com/',
        title: 'Example',
        userControlled: true,
      );
    await _pumpChat(tester, api);
    await tester.pump(const Duration(milliseconds: 300));
    await tester.ensureVisible(find.text('Open browser'));
    await tester.pump(const Duration(milliseconds: 100));
    await tester.tapAt(tester.getCenter(find.text('Open browser')));
    await tester.pump(const Duration(milliseconds: 200));
    await tester.pump(const Duration(milliseconds: 500));
    final hidden = tester.widget<TextField>(find.byType(TextField).last);
    hidden.onChanged!('😀');
    hidden.onChanged!('');
    await tester.pump(const Duration(milliseconds: 100));
    final backspaces = api.inputs
        .where((i) => i['type'] == 'key' && i['key'] == 'Backspace')
        .length;
    expect(backspaces, 1);
    await _dispose(tester);
  });

  testWidgets('settings save after a failed load does not overwrite', (
    tester,
  ) async {
    final api = _FakeSettingsApi(failFirstLoad: true);
    await _pumpSettings(tester, api);
    await tester.pumpAndSettle();
    // Form shows defaults because the load failed; fill the fields
    // that validation needs, then Save.
    final fields = find.byType(TextField);
    await tester.enterText(fields.at(3), 'some-model');
    await tester.enterText(fields.at(6), '15');
    await tester.tap(find.text('Save settings'));
    await tester.pumpAndSettle();
    // Nothing was written to the server; instead the real settings
    // (Groq) were loaded for review.
    expect(api.writes, isEmpty);
    expect(find.text('Groq API key'), findsOneWidget);
  });

  testWidgets('provider dropdown follows the pasted-key auto-switch', (
    tester,
  ) async {
    final api = _FakeSettingsApi();
    await _pumpSettings(tester, api);
    await tester.pumpAndSettle();
    await tester.enterText(
      find.byKey(const Key('providerApiKeyField')),
      'gsk_testkey123',
    );
    await tester.pump();
    expect(find.text('Groq API key'), findsOneWidget);
    expect(find.text('Groq — free'), findsOneWidget);
  });

  testWidgets('empty tasks screen can be refreshed', (tester) async {
    await tester.pumpWidget(
      MaterialApp(
        home: Scaffold(body: TasksScreen(api: _FakeTasksApi())),
      ),
    );
    await tester.pumpAndSettle();
    expect(find.textContaining('No tasks yet'), findsOneWidget);
    expect(find.byType(RefreshIndicator), findsOneWidget);
  });

  test('task parsing tolerates malformed server payloads', () {
    final task = LindaTask.fromJson({
      'id': 't9',
      'message': 'hi',
      'status': 'running',
      'steps': [
        {'n': 1, 'action': 'ok', 'thought': '', 'result': ''},
        'garbage',
        42,
      ],
      'partial': 'not-a-map',
      'pending_approval': 'nope',
    });
    expect(task.steps, hasLength(1));
    expect(task.partialText, isNull);
    expect(task.pendingApproval, isNull);
  });

  test('server URL without scheme is normalized', () {
    expect(
      ServerConfig(baseUrl: '192.168.1.5:8000/', apiToken: '').baseUrl,
      'http://192.168.1.5:8000',
    );
    expect(
      ServerConfig(baseUrl: ' https://example.com/ ', apiToken: '').baseUrl,
      'https://example.com',
    );
  });
}

class _FakeTasksApi extends ApiClient {
  _FakeTasksApi()
    : super(ServerConfig(baseUrl: 'http://127.0.0.1:8000', apiToken: ''));

  @override
  Future<List<LindaTask>> getTasks() async => [];

  @override
  Future<List<TaskHistoryEntry>> getTaskHistory({int limit = 50}) async => [];
}

class _FakeSettingsApi extends ApiClient {
  _FakeSettingsApi({this.failFirstLoad = false})
    : super(ServerConfig(baseUrl: 'http://127.0.0.1:8000', apiToken: ''));

  final bool failFirstLoad;
  int _loads = 0;
  final List<Map<String, dynamic>> writes = [];

  @override
  Future<AppSettings> getSettings() async {
    _loads++;
    if (failFirstLoad && _loads == 1) {
      throw ApiException("Can't reach the server.");
    }
    final provider = failFirstLoad ? 'groq' : 'gemini';
    return AppSettings(
      provider: provider,
      providerLabel: provider == 'groq' ? 'Groq' : 'Gemini',
      model: provider == 'groq'
          ? 'llama-3.3-70b-versatile'
          : 'gemini-2.5-flash',
      keySet: false,
      keyMasked: '',
      providerKeySet: const {
        'gemini': false,
        'groq': false,
        'openrouter': false,
        'anthropic': false,
        'openai': false,
      },
      providerKeyMasked: const {
        'gemini': '',
        'groq': '',
        'openrouter': '',
        'anthropic': '',
        'openai': '',
      },
      providerModels: const {
        'gemini': 'gemini-2.5-flash',
        'groq': 'llama-3.3-70b-versatile',
        'openrouter': '',
        'anthropic': '',
        'openai': '',
      },
      geminiModel: 'gemini-2.5-flash',
      geminiKeySet: false,
      geminiKeyMasked: '',
      approvalMode: 'auto',
      browserHeadless: false,
      maxAgentSteps: 15,
    );
  }

  @override
  Future<void> updateSettings(Map<String, dynamic> values) async {
    writes.add(values);
  }

  @override
  Future<List<ConnectionStatus>> getConnections() async => [];

  @override
  Future<List<MemoryFact>> getMemories() async => [];
}

Future<void> _pumpSettings(WidgetTester tester, _FakeSettingsApi api) async {
  tester.view.physicalSize = const Size(800, 6000);
  tester.view.devicePixelRatio = 1.0;
  addTearDown(tester.view.resetPhysicalSize);
  addTearDown(tester.view.resetDevicePixelRatio);
  await _mockStorage();
  await tester.pumpWidget(
    MaterialApp(
      home: Scaffold(
        body: SettingsScreen(
          api: api,
          config: ServerConfig(baseUrl: 'http://127.0.0.1:8000', apiToken: ''),
          darkMode: false,
          onThemeChanged: (_) {},
          fontSize: 'medium',
          onFontSizeChanged: (_) {},
          onConfigChanged: (_) {},
        ),
      ),
    ),
  );
}
