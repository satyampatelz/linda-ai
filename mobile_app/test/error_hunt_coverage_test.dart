import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:linda/api.dart';
import 'package:linda/screens/chat_screen.dart';
import 'package:linda/screens/settings_screen.dart';
import 'package:linda/screens/status_screen.dart';
import 'package:linda/screens/tasks_screen.dart';
import 'package:linda/storage.dart';
import 'package:linda/theme.dart';

LindaTask _task({
  String status = 'done',
  String? result = 'All done.',
  PendingApproval? approval,
  String? partialKind,
  String? partialText,
}) => LindaTask(
  id: 't1',
  message: 'hi',
  status: status,
  steps: const [],
  result: result,
  error: null,
  createdAt: '',
  pendingApproval: approval,
  partialKind: partialKind,
  partialText: partialText,
);

class _FakeApi extends ApiClient {
  _FakeApi()
    : super(ServerConfig(baseUrl: 'http://127.0.0.1:8000', apiToken: ''));

  bool? lastNewConversation;
  int stopCalls = 0;
  bool? approved;
  Future<LindaTask> Function(String)? onGetTask;
  List<LindaTask> tasks = [];
  int taskLoads = 0;
  int healthLoads = 0;
  int memoryLoads = 0;
  bool memoryFailsFirst = false;

  @override
  Future<(String, int?)> startChat(
    String message, {
    int? conversationId,
    bool newConversation = false,
    String mode = 'queue',
  }) async {
    lastNewConversation = newConversation;
    return ('t1', 1);
  }

  @override
  Future<LindaTask> getTask(String taskId) =>
      onGetTask?.call(taskId) ?? Future.value(_task());

  @override
  Future<void> stopTask(String taskId) async => stopCalls++;

  @override
  Future<void> approveTask(String taskId, bool approve) async =>
      approved = approve;

  @override
  Future<List<Conversation>> getConversations() async => [];

  @override
  Future<List<MessagingPending>> getMessagingPending() async => [];

  @override
  Future<BrowserState?> browserState() async => null;

  @override
  Future<List<LindaTask>> getTasks() async {
    taskLoads++;
    return tasks;
  }

  @override
  Future<List<TaskHistoryEntry>> getTaskHistory({int limit = 50}) async => [];

  @override
  Future<HealthDetailed> getHealthDetailed() async {
    healthLoads++;
    return HealthDetailed(allOk: true, checks: const [], uptimeSeconds: 61);
  }

  @override
  Future<AppSettings> getSettings() async => AppSettings(
    provider: 'gemini',
    providerLabel: 'Gemini',
    model: 'gemini-2.5-flash',
    keySet: true,
    keyMasked: 'AIza••••1234',
    providerKeySet: const {'gemini': true},
    providerKeyMasked: const {'gemini': 'AIza••••1234'},
    providerModels: const {'gemini': 'gemini-2.5-flash'},
    geminiModel: 'gemini-2.5-flash',
    geminiKeySet: true,
    geminiKeyMasked: 'AIza••••1234',
    approvalMode: 'auto',
    browserHeadless: false,
    maxAgentSteps: 15,
  );

  @override
  Future<List<ConnectionStatus>> getConnections() async => [];

  @override
  Future<List<MemoryFact>> getMemories() async {
    memoryLoads++;
    if (memoryFailsFirst && memoryLoads == 1) {
      throw ApiException("Can't reach the server.");
    }
    return [MemoryFact(key: 'name', value: 'Alex', updatedAt: '')];
  }
}

Future<void> _mockStorage() async {
  TestDefaultBinaryMessengerBinding.instance.defaultBinaryMessenger
      .setMockMethodCallHandler(
        const MethodChannel('plugins.it_nomads.com/flutter_secure_storage'),
        (call) async => null,
      );
}

Future<void> _pumpChat(
  WidgetTester tester,
  _FakeApi api, {
  bool dark = false,
}) async {
  tester.view.physicalSize = const Size(800, 1600);
  tester.view.devicePixelRatio = 1.0;
  addTearDown(tester.view.resetPhysicalSize);
  addTearDown(tester.view.resetDevicePixelRatio);
  await _mockStorage();
  await tester.pumpWidget(
    MaterialApp(
      theme: LindaTheme.light(),
      darkTheme: LindaTheme.dark(),
      themeMode: dark ? ThemeMode.dark : ThemeMode.light,
      home: Scaffold(
        body: ChatScreen(api: api, onAuthError: () {}),
      ),
    ),
  );
  await tester.pump(const Duration(milliseconds: 50));
}

Future<void> _send(WidgetTester tester, String text) async {
  await tester.enterText(find.byType(TextField).last, text);
  await tester.pump();
  await tester.tap(
    find.byWidgetPredicate((w) => w is LindaIcon && w.name == 'send'),
  );
  await tester.pump(const Duration(milliseconds: 100));
}

void main() {
  testWidgets('first send creates a fresh chat; partial streams; stop works', (
    tester,
  ) async {
    var polls = 0;
    final api = _FakeApi()
      ..onGetTask = (_) async {
        polls++;
        if (polls == 1) {
          return _task(
            status: 'running',
            result: null,
            partialKind: 'answer',
            partialText: 'Partial reply…',
          );
        }
        return _task(status: 'stopped', result: 'Task stopped.');
      };
    await _pumpChat(tester, api);
    await _send(tester, 'hello');
    // Fresh chat on first open: server creates it on first message.
    expect(api.lastNewConversation, isTrue);
    expect(find.text('Partial reply…'), findsOneWidget);

    await tester.tap(
      find.byWidgetPredicate((w) => w is LindaIcon && w.name == 'stop'),
    );
    await tester.pump(const Duration(seconds: 1));
    expect(api.stopCalls, 1);
    expect(find.text('Task stopped.'), findsOneWidget);
    await tester.pumpWidget(const SizedBox());
  });

  testWidgets('approval card approve reaches the server', (tester) async {
    var polls = 0;
    final api = _FakeApi()
      ..onGetTask = (_) async {
        polls++;
        return polls == 1
            ? _task(
                status: 'waiting_approval',
                result: null,
                approval: PendingApproval(action: 'push', detail: 'to main'),
              )
            : _task();
      };
    await _pumpChat(tester, api);
    await _send(tester, 'push it');
    expect(find.text('Approval needed'), findsOneWidget);
    await tester.tap(find.text('Approve'));
    await tester.pump(const Duration(seconds: 1));
    expect(api.approved, isTrue);
    expect(find.text('All done.'), findsOneWidget);
    await tester.pumpWidget(const SizedBox());
  });

  testWidgets('tasks reload when the tab becomes visible; detail polls', (
    tester,
  ) async {
    final api = _FakeApi();
    Widget app(bool active) => MaterialApp(
      home: Scaffold(
        body: TasksScreen(api: api, active: active),
      ),
    );
    await tester.pumpWidget(app(false));
    await tester.pumpAndSettle();
    expect(find.textContaining('No tasks yet'), findsOneWidget);

    // A task was sent in Chat meanwhile; returning to the tab shows it.
    api.tasks = [_task(status: 'running', result: null)];
    api.onGetTask = (_) async => _task();
    await tester.pumpWidget(app(true));
    await tester.pumpAndSettle();
    expect(find.text('hi'), findsOneWidget);
    expect(find.text('Running'), findsOneWidget);

    // Detail of a running task updates instead of freezing.
    await tester.tapAt(tester.getCenter(find.byType(ListTile)));
    await tester.pump(const Duration(milliseconds: 200));
    await tester.pump(const Duration(milliseconds: 400));
    expect(find.text('running'), findsOneWidget);
    await tester.pump(const Duration(seconds: 3));
    expect(find.text('done'), findsOneWidget);
    expect(find.text('All done.'), findsOneWidget);
    await tester.pumpWidget(const SizedBox());
  });

  testWidgets('status reloads when the tab becomes visible', (tester) async {
    final api = _FakeApi();
    Widget app(bool active) => MaterialApp(
      home: Scaffold(
        body: StatusScreen(api: api, active: active),
      ),
    );
    await tester.pumpWidget(app(false));
    await tester.pumpAndSettle();
    final loads = api.healthLoads;
    await tester.pumpWidget(app(true));
    await tester.pumpAndSettle();
    expect(api.healthLoads, greaterThan(loads));
    expect(find.text('Linda is ready'), findsOneWidget);
  });

  testWidgets('memory load failure offers Retry, then shows facts', (
    tester,
  ) async {
    tester.view.physicalSize = const Size(800, 6000);
    tester.view.devicePixelRatio = 1.0;
    addTearDown(tester.view.resetPhysicalSize);
    addTearDown(tester.view.resetDevicePixelRatio);
    await _mockStorage();
    final api = _FakeApi()..memoryFailsFirst = true;
    await tester.pumpWidget(
      MaterialApp(
        home: Scaffold(
          body: SettingsScreen(
            api: api,
            config: ServerConfig(
              baseUrl: 'http://127.0.0.1:8000',
              apiToken: '',
            ),
            darkMode: true,
            onThemeChanged: (_) {},
            fontSize: 'medium',
            onFontSizeChanged: (_) {},
            onConfigChanged: (_) {},
          ),
        ),
      ),
    );
    await tester.pumpAndSettle();
    expect(find.textContaining("Couldn't load saved facts"), findsOneWidget);
    await tester.tap(find.text('Retry').last);
    await tester.pumpAndSettle();
    expect(find.textContaining('Alex'), findsOneWidget);
  });

  testWidgets('chat renders in dark mode without errors', (tester) async {
    final api = _FakeApi();
    await _pumpChat(tester, api, dark: true);
    await _send(tester, 'dark hello');
    await tester.pump(const Duration(milliseconds: 200));
    expect(find.text('All done.'), findsOneWidget);
    expect(tester.takeException(), isNull);
    await tester.pumpWidget(const SizedBox());
  });
}
