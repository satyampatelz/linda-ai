import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:linda/api.dart';
import 'package:linda/screens/settings_screen.dart';
import 'package:linda/storage.dart';

/// Edits made while a Settings load or save is still in flight must
/// survive it: a late GET /settings (or the reload after Save) used
/// to overwrite the model/key fields with the server values, wiping
/// what the user had just typed, and a late "Test key" result showed
/// under the provider the user had already switched away from.
/// Regression tests for the round-3 fix.
class _DelayedFakeApi extends ApiClient {
  _DelayedFakeApi()
      : super(
          ServerConfig(baseUrl: 'http://127.0.0.1:8000', apiToken: ''),
        );

  final settingsCompleter = Completer<AppSettings>();
  final saveCompleter = Completer<void>();
  final testCompleter = Completer<(bool, String)>();

  /// When set, the SECOND getSettings call (the reload after Save)
  /// waits on this instead of reusing the first result — lets a test
  /// type while the reload is in flight.
  Completer<AppSettings>? secondSettingsCompleter;
  int _settingsCalls = 0;

  AppSettings get _settings => AppSettings(
        provider: 'gemini',
        providerLabel: 'Gemini',
        model: 'gemini-2.5-flash',
        keySet: true,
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
          'groq': 'llama-3.3-70b-versatile',
          'openrouter': '',
          'anthropic': '',
          'openai': '',
        },
        geminiModel: 'gemini-2.5-flash',
        geminiKeySet: true,
        geminiKeyMasked: 'AIza••••1234',
        approvalMode: 'auto',
        browserHeadless: false,
        maxAgentSteps: 15,
      );

  @override
  Future<AppSettings> getSettings() {
    _settingsCalls++;
    if (_settingsCalls > 1 && secondSettingsCompleter != null) {
      return secondSettingsCompleter!.future;
    }
    return settingsCompleter.future;
  }

  @override
  Future<void> updateSettings(Map<String, dynamic> values) =>
      saveCompleter.future;

  @override
  Future<(bool, String)> testProvider(String provider) =>
      testCompleter.future;

  @override
  Future<List<ConnectionStatus>> getConnections() async => [];

  @override
  Future<List<MemoryFact>> getMemories() async => [];
}

Future<void> _mockSecureStorage() async {
  TestDefaultBinaryMessengerBinding.instance.defaultBinaryMessenger
      .setMockMethodCallHandler(
    const MethodChannel('plugins.it_nomads.com/flutter_secure_storage'),
    (call) async => null,
  );
}

Future<void> _pumpSettings(WidgetTester tester, _DelayedFakeApi api) async {
  tester.view.physicalSize = const Size(800, 6000);
  tester.view.devicePixelRatio = 1.0;
  addTearDown(tester.view.resetPhysicalSize);
  addTearDown(tester.view.resetDevicePixelRatio);
  await _mockSecureStorage();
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
}

/// TextFields in build order: URL, API token, provider key, model,
/// memory key, memory value, max steps.
TextField _modelField(WidgetTester tester) =>
    tester.widgetList<TextField>(find.byType(TextField)).elementAt(3);

Future<void> _switchProvider(WidgetTester tester, String itemText) async {
  await tester.tap(find.text('Gemini — free (default)'));
  await tester.pump();
  await tester.tap(find.text(itemText).last);
  await tester.pump();
}

void main() {
  testWidgets('edits typed while Save is in flight survive the reload',
      (tester) async {
    final api = _DelayedFakeApi();
    await _pumpSettings(tester, api);
    api.settingsCompleter.complete(api._settings);
    await tester.pumpAndSettle();
    expect(_modelField(tester).controller?.text, 'gemini-2.5-flash');

    await tester.tap(find.text('Save settings'));
    await tester.pump();
    expect(find.text('Saving…'), findsOneWidget);

    // While the save is still in flight: switch provider, type a
    // model and a key for the new provider.
    await _switchProvider(tester, 'Groq — free');
    await tester.enterText(
        find.byWidget(_modelField(tester)), 'llama-test-model-xyz');
    await tester.enterText(
        find.byKey(const Key('providerApiKeyField')), 'gsk_testkey123');
    await tester.pump();

    api.saveCompleter.complete();
    await tester.pumpAndSettle();

    expect(find.text('Settings saved — applied without a restart.'),
        findsOneWidget);
    expect(_modelField(tester).controller?.text, 'llama-test-model-xyz');
    expect(
        tester
            .widget<TextField>(find.byKey(const Key('providerApiKeyField')))
            .controller
            ?.text,
        'gsk_testkey123');
  });

  testWidgets('edits typed while the post-save reload runs survive it',
      (tester) async {
    // The first load shows a spinner, so nothing can be typed while
    // IT runs — the load race that can actually happen is the reload
    // after Save, while the form stays visible and editable.
    final api = _DelayedFakeApi();
    api.secondSettingsCompleter = Completer<AppSettings>();
    await _pumpSettings(tester, api);
    api.settingsCompleter.complete(api._settings);
    await tester.pumpAndSettle();
    expect(_modelField(tester).controller?.text, 'gemini-2.5-flash');

    await tester.tap(find.text('Save settings'));
    await tester.pump();
    api.saveCompleter.complete();
    await tester.pump(); // save done; the reload is now in flight

    await tester.enterText(
        find.byKey(const Key('providerModelField')), 'typed-during-reload');
    await tester.pump();

    api.secondSettingsCompleter!.complete(api._settings);
    await tester.pumpAndSettle();

    expect(_modelField(tester).controller?.text, 'typed-during-reload');
  });

  testWidgets('a test-key result is dropped if the provider changed',
      (tester) async {
    final api = _DelayedFakeApi();
    await _pumpSettings(tester, api);
    api.settingsCompleter.complete(api._settings);
    await tester.pumpAndSettle();

    await tester.tap(find.text('Test key'));
    await tester.pump();
    expect(find.text('Testing…'), findsOneWidget);

    await _switchProvider(tester, 'Groq — free');

    api.testCompleter.complete((false, 'Gemini key is invalid.'));
    await tester.pumpAndSettle();

    // The Gemini result must not show under the Groq fields.
    expect(find.text('Gemini key is invalid.'), findsNothing);
  });
}
