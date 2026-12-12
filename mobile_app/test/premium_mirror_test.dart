import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:linda/api.dart';
import 'package:linda/screens/settings_screen.dart';
import 'package:linda/storage.dart';

/// Premium-mirror behaviour: the saved API key stays masked
/// (••••••••) until the explicit View tap, Hide re-masks it, and
/// Settings > Connections rows open a detail sheet on tap.
class _FakeApi extends ApiClient {
  _FakeApi()
    : super(ServerConfig(baseUrl: 'http://127.0.0.1:8000', apiToken: ''));

  int viewKeyCalls = 0;
  bool keySaved = true;
  final List<Map<String, dynamic>> settingsWrites = [];

  @override
  Future<AppSettings> getSettings() async => AppSettings(
    provider: 'gemini',
    providerLabel: 'Gemini',
    model: 'gemini-2.5-flash',
    keySet: keySaved,
    keyMasked: 'AIza••••1234',
    providerKeySet: const {
      'gemini': true,
      'groq': false,
      'openrouter': false,
      'anthropic': false,
      'openai': false,
    },
    providerKeyMasked: const {
      'gemini': 'AIza••••1234',
      'groq': '',
      'openrouter': '',
      'anthropic': '',
      'openai': '',
    },
    providerModels: const {
      'gemini': 'gemini-2.5-flash',
      'groq': '',
      'openrouter': '',
      'anthropic': '',
      'openai': '',
    },
    geminiModel: 'gemini-2.5-flash',
    geminiKeySet: keySaved,
    geminiKeyMasked: 'AIza••••1234',
    approvalMode: 'auto',
    browserHeadless: false,
    maxAgentSteps: 15,
  );

  @override
  Future<void> updateSettings(Map<String, dynamic> values) async {
    settingsWrites.add(values);
    if (values['gemini_api_key'] == '') keySaved = false;
  }

  @override
  Future<String> viewProviderKey(String provider) async {
    viewKeyCalls++;
    return 'AIza-test-full-key';
  }

  @override
  Future<List<ConnectionStatus>> getConnections() async => [
    ConnectionStatus(
      id: 'whatsapp',
      name: 'WhatsApp',
      status: 'incomplete',
      detail: 'Token saved, webhook not verified yet.',
      hint: 'Verify the webhook in the Meta dashboard.',
    ),
  ];

  @override
  Future<List<MemoryFact>> getMemories() async => [];
}

void main() {
  test('BrowserState parses tabs + active_tab (and tolerates none)', () {
    final state = BrowserState.fromJson({
      'open': true,
      'url': 'https://example.com/',
      'title': 'Example',
      'user_controlled': true,
      'tabs': [
        {
          'id': 1,
          'url': 'https://example.com/',
          'title': 'Example',
          'active': true,
        },
        {'id': 't2', 'url': 'https://dart.dev/', 'title': '', 'active': false},
      ],
      'active_tab': 1,
    });
    expect(state.tabs, hasLength(2));
    expect(state.tabs.first.rawId, 1);
    expect(state.tabs.last.label, 'dart.dev');
    expect(state.activeTabId, '1');

    final old = BrowserState.fromJson({'open': false});
    expect(old.tabs, isEmpty);
    expect(old.activeTabId, isNull);
  });

  testWidgets('saved key masked until View, Hide re-masks; '
      'connection row opens detail', (tester) async {
    tester.view.physicalSize = const Size(800, 6000);
    tester.view.devicePixelRatio = 1.0;
    addTearDown(tester.view.resetPhysicalSize);
    addTearDown(tester.view.resetDevicePixelRatio);
    final api = _FakeApi();
    await tester.pumpWidget(
      MaterialApp(
        home: Scaffold(
          body: SettingsScreen(
            api: api,
            config: ServerConfig(
              baseUrl: 'http://127.0.0.1:8000',
              apiToken: '',
            ),
            darkMode: false,
            onThemeChanged: (_) {},
            fontSize: 'medium',
            onFontSizeChanged: (_) {},
            onConfigChanged: (_) {},
          ),
        ),
      ),
    );
    await tester.pumpAndSettle();

    // Masked by default; the full key is nowhere and not fetched.
    expect(find.textContaining('••••••••'), findsOneWidget);
    expect(find.text('AIza-test-full-key'), findsNothing);
    expect(api.viewKeyCalls, 0);

    await tester.tap(find.text('View'));
    await tester.pumpAndSettle();
    expect(api.viewKeyCalls, 1);
    expect(find.text('AIza-test-full-key'), findsOneWidget);

    await tester.tap(find.text('Hide'));
    await tester.pumpAndSettle();
    expect(find.text('AIza-test-full-key'), findsNothing);
    expect(find.textContaining('••••••••'), findsOneWidget);

    // Connections: list row -> tap -> detail sheet.
    expect(find.text('WhatsApp'), findsOneWidget);
    expect(find.text('Token saved, webhook not verified yet.'), findsNothing);
    await tester.tap(find.text('WhatsApp'));
    await tester.pumpAndSettle();
    expect(find.text('Token saved, webhook not verified yet.'), findsOneWidget);
    expect(find.text('How to connect'), findsOneWidget);
  });
  testWidgets('Remove asks first: Cancel keeps key, Confirm removes', (
    tester,
  ) async {
    tester.view.physicalSize = const Size(800, 6000);
    tester.view.devicePixelRatio = 1.0;
    addTearDown(tester.view.resetPhysicalSize);
    addTearDown(tester.view.resetDevicePixelRatio);
    final api = _FakeApi();
    await tester.pumpWidget(
      MaterialApp(
        home: Scaffold(
          body: SettingsScreen(
            api: api,
            config: ServerConfig(
              baseUrl: 'http://127.0.0.1:8000',
              apiToken: '',
            ),
            darkMode: false,
            onThemeChanged: (_) {},
            fontSize: 'medium',
            onFontSizeChanged: (_) {},
            onConfigChanged: (_) {},
          ),
        ),
      ),
    );
    await tester.pumpAndSettle();
    expect(find.text('Remove'), findsOneWidget);

    // Cancel: dialog closes, nothing written, key still saved.
    await tester.tap(find.text('Remove'));
    await tester.pumpAndSettle();
    expect(find.text('Remove saved key?'), findsOneWidget);
    await tester.tap(find.text('Cancel'));
    await tester.pumpAndSettle();
    expect(find.text('Remove saved key?'), findsNothing);
    expect(api.settingsWrites, isEmpty);
    expect(find.textContaining('••••••••'), findsOneWidget);

    // Confirm remove: empty key written, saved-key box gone.
    await tester.tap(find.text('Remove'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Confirm remove'));
    await tester.pumpAndSettle();
    expect(api.settingsWrites, [
      {'gemini_api_key': ''},
    ]);
    expect(find.text('Remove'), findsNothing);
  });
}
