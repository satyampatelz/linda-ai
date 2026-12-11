import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:linda/api.dart';
import 'package:linda/screens/settings_screen.dart';
import 'package:linda/storage.dart';

/// Pasting a key whose prefix names another provider (e.g. a Groq
/// "gsk_..." key while Gemini is selected) auto-switches the provider
/// dropdown — and must NOT wipe the pasted key. Regression test for
/// the round-2 fix: _showProvider used to clear the key field on
/// every switch, so the just-pasted key vanished and had to be
/// pasted a second time.
class _FakeApi extends ApiClient {
  _FakeApi()
      : super(
          ServerConfig(baseUrl: 'http://127.0.0.1:8000', apiToken: ''),
        );

  @override
  Future<AppSettings> getSettings() async => AppSettings(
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
          'groq': '',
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
  Future<List<ConnectionStatus>> getConnections() async => [];

  @override
  Future<List<MemoryFact>> getMemories() async => [];
}

void main() {
  testWidgets('pasting a Groq key keeps the key after the auto-switch',
      (tester) async {
    // Tall viewport: the Settings ListView only builds visible
    // children, and the key field sits far down the list.
    tester.view.physicalSize = const Size(800, 6000);
    tester.view.devicePixelRatio = 1.0;
    addTearDown(tester.view.resetPhysicalSize);
    addTearDown(tester.view.resetDevicePixelRatio);
    await tester.pumpWidget(
      MaterialApp(
        // SettingsScreen returns a bare ListView (in the app it sits
        // inside HomeScreen's Scaffold) — the test needs one too.
        home: Scaffold(
          body: SettingsScreen(
            api: _FakeApi(),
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

    final field = find.byKey(const Key('providerApiKeyField'));
    expect(field, findsOneWidget);
    expect(find.text('Gemini API key'), findsOneWidget);

    await tester.enterText(field, 'gsk_testkey123');
    await tester.pump();

    // The provider auto-switched to Groq …
    expect(find.text('Groq API key'), findsOneWidget);
    // … and the pasted key survived the switch.
    final textField = tester.widget<TextField>(field);
    expect(textField.controller?.text, 'gsk_testkey123');
  });
}
