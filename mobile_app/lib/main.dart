import 'dart:async';

import 'package:flutter/material.dart';

import 'api.dart';
import 'screens/chat_screen.dart';
import 'screens/settings_screen.dart';
import 'screens/status_screen.dart';
import 'screens/tasks_screen.dart';
import 'storage.dart';
import 'theme.dart';

void main() {
  runApp(const LindaApp());
}

/// Linda — the phone app. Four tabs (Chat, Tasks, Settings, Status)
/// talking to the same FastAPI backend as the PWA, on the laptop
/// (http://127.0.0.1:8000) or the Oracle cloud server — whichever the
/// user set in Settings. Same agent, same tasks, both devices.
class LindaApp extends StatefulWidget {
  const LindaApp({super.key});

  @override
  State<LindaApp> createState() => _LindaAppState();
}

class _LindaAppState extends State<LindaApp> {
  ServerConfig? _config;
  late ApiClient _api;
  bool _darkMode = false;
  String _fontSize = 'medium';

  @override
  void initState() {
    super.initState();
    _loadConfig();
  }

  Future<void> _loadConfig() async {
    final config = await ServerConfig.load();
    final darkMode = await ThemePrefs.loadDarkMode();
    final fontSize = await FontSizePrefs.loadFontSize();
    if (!mounted) return;
    setState(() {
      _config = config;
      _api = ApiClient(config);
      _darkMode = darkMode;
      _fontSize = fontSize;
    });
  }

  Future<void> _setDarkMode(bool value) async {
    setState(() => _darkMode = value);
    await ThemePrefs.saveDarkMode(value);
  }

  Future<void> _setFontSize(String value) async {
    setState(() => _fontSize = value);
    await FontSizePrefs.saveFontSize(value);
  }

  @override
  Widget build(BuildContext context) {
    return MaterialApp(
      title: 'Linda',
      debugShowCheckedModeBanner: false,
      theme: LindaTheme.light(),
      darkTheme: LindaTheme.dark(),
      themeMode: _darkMode ? ThemeMode.dark : ThemeMode.light,
      home: _config == null
          ? const _LoadingSplash()
          : HomeScreen(
              api: _api,
              config: _config!,
              darkMode: _darkMode,
              onThemeChanged: _setDarkMode,
              fontSize: _fontSize,
              onFontSizeChanged: _setFontSize,
              onConfigChanged: (config) {
                setState(() => _config = config);
              },
            ),
    );
  }
}

class _LoadingSplash extends StatelessWidget {
  const _LoadingSplash();

  @override
  Widget build(BuildContext context) {
    return const Scaffold(
      body: LindaBackground(
        child: Center(
          child: Column(
            mainAxisSize: MainAxisSize.min,
            children: [
              LindaLogo(size: 64),
              SizedBox(height: 16),
              Text(
                'Linda',
                style: TextStyle(fontSize: 24, fontWeight: FontWeight.w800),
              ),
              SizedBox(height: 24),
              CircularProgressIndicator(),
            ],
          ),
        ),
      ),
    );
  }
}

class HomeScreen extends StatefulWidget {
  const HomeScreen({
    required this.api,
    required this.config,
    required this.darkMode,
    required this.onThemeChanged,
    required this.fontSize,
    required this.onFontSizeChanged,
    required this.onConfigChanged,
    super.key,
  });

  final ApiClient api;
  final ServerConfig config;
  final bool darkMode;
  final void Function(bool darkMode) onThemeChanged;
  final String fontSize;
  final void Function(String fontSize) onFontSizeChanged;
  final void Function(ServerConfig config) onConfigChanged;

  @override
  State<HomeScreen> createState() => _HomeScreenState();
}

class _HomeScreenState extends State<HomeScreen> {
  int _tab = 0;
  bool _online = false;
  bool _keySet = false; // active brain has a saved key, from /health
  bool _checkingHealth = false;
  String _providerLabel = 'Gemini'; // active brain, from /health
  Timer? _healthTimer;

  @override
  void initState() {
    super.initState();
    _refreshHealth();
    _healthTimer = Timer.periodic(const Duration(seconds: 30), (_) {
      _refreshHealth();
    });
    // First run ever: show the welcome tour once the first frame is
    // up; never again unless asked from Settings → Help.
    WidgetsBinding.instance.addPostFrameCallback((_) async {
      if (!mounted) return;
      final done = await TourPrefs.loadTourDone();
      if (!mounted || done) return;
      await _showTour();
    });
  }

  /// The welcome tour: four short steps (chat, browser panel,
  /// connections, settings). Returns when the user finishes or skips
  /// it — either way it is marked done and never auto-shows again.
  Future<void> _showTour() async {
    await showDialog<void>(
      context: context,
      barrierDismissible: false,
      builder: (context) => const _WelcomeTourDialog(),
    );
    await TourPrefs.saveTourDone();
  }

  @override
  void dispose() {
    _healthTimer?.cancel();
    super.dispose();
  }

  Future<void> _refreshHealth() async {
    if (_checkingHealth) return; // one check at a time
    _checkingHealth = true;
    try {
      final health = await widget.api.getHealth();
      if (!mounted) return;
      // Premium header: "<Brain> • Online" under the name while the
      // server answers; the pill shows the same state. Server up
      // but no brain key saved is "No key" (amber), not "Ready" —
      // chat cannot work yet, like the PWA header.
      setState(() {
        _online = true;
        _keySet = health['key_set'] == true;
        final label = health['provider_label'];
        if (label is String && label.isNotEmpty) _providerLabel = label;
      });
    } catch (_) {
      if (!mounted) return;
      setState(() {
        _online = false;
      });
    } finally {
      _checkingHealth = false;
    }
  }

  void _onAuthError() {
    // Wrong/missing token — send the user to Settings to fix it.
    setState(() => _tab = 2);
    ScaffoldMessenger.of(context).showSnackBar(
      const SnackBar(
        content: Text(
          'API token is wrong or missing — enter the correct server token in Settings.',
        ),
        backgroundColor: LindaTheme.danger,
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    final dark = LindaTheme.isDark(context);
    return Scaffold(
      extendBodyBehindAppBar: true,
      appBar: AppBar(
        title: Row(
          children: [
            const LindaLogo(),
            const SizedBox(width: 10),
            Expanded(
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                mainAxisSize: MainAxisSize.min,
                children: [
                  const Text('Linda'),
                  Text(
                    !_online
                        ? 'Offline'
                        : _keySet
                        ? '$_providerLabel • Online'
                        : '$_providerLabel • No key',
                    style: TextStyle(
                      fontSize: 11,
                      fontWeight: FontWeight.w400,
                      color: LindaTheme.mutedFor(context),
                    ),
                  ),
                ],
              ),
            ),
            AnimatedContainer(
              duration: const Duration(milliseconds: 350),
              curve: Curves.easeOut,
              padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 5),
              decoration: BoxDecoration(
                color: _online && _keySet
                    ? const Color(0xFFDCFCE7)
                    : _online
                    ? const Color(0xFFFEF3C7)
                    : LindaTheme.glassStrongFor(context),
                borderRadius: BorderRadius.circular(999),
                border: Border.all(
                  color: _online && _keySet
                      ? const Color(0xFFBBF7D0)
                      : _online
                      ? const Color(0xFFFDE68A)
                      : LindaTheme.borderFor(context),
                ),
                boxShadow: LindaTheme.glassShadow(context),
              ),
              child: Text(
                !_online
                    ? '● Offline'
                    : _keySet
                    ? '● Ready'
                    : '● No key',
                style: TextStyle(
                  fontSize: 12,
                  fontWeight: FontWeight.w600,
                  color: !_online
                      ? LindaTheme.danger
                      : _keySet
                      ? LindaTheme.green
                      : LindaTheme.amber,
                ),
              ),
            ),
          ],
        ),
      ),
      body: LindaBackground(
        child: SafeArea(
          child: IndexedStack(
            index: _tab,
            children: [
              ChatScreen(
                api: widget.api,
                onAuthError: _onAuthError,
                fontSize: widget.fontSize,
                active: _tab == 0,
              ),
              TasksScreen(api: widget.api, active: _tab == 1),
              SettingsScreen(
                api: widget.api,
                config: widget.config,
                darkMode: widget.darkMode,
                onThemeChanged: widget.onThemeChanged,
                fontSize: widget.fontSize,
                onFontSizeChanged: widget.onFontSizeChanged,
                onShowTour: _showTour,
                onConfigChanged: (config) {
                  widget.onConfigChanged(config);
                  _refreshHealth();
                },
                onOpenChat: () => setState(() => _tab = 0),
                active: _tab == 2,
              ),
              StatusScreen(api: widget.api, active: _tab == 3),
            ],
          ),
        ),
      ),
      bottomNavigationBar: BottomNavigationBar(
        currentIndex: _tab,
        onTap: (i) => setState(() => _tab = i),
        type: BottomNavigationBarType.fixed,
        elevation: 12,
        selectedLabelStyle: const TextStyle(
          fontSize: 11.5,
          fontWeight: FontWeight.w700,
        ),
        unselectedLabelStyle: const TextStyle(
          fontSize: 11.5,
          fontWeight: FontWeight.w500,
        ),
        backgroundColor: dark
            ? const Color(0xE61E2748)
            : Colors.white.withValues(alpha: 0.85),
        selectedItemColor: LindaTheme.accent,
        unselectedItemColor: LindaTheme.mutedFor(context),
        // Custom hand-drawn tab icons (v0.5): the selected tab shows
        // the icon in its own gradient, unselected tabs are muted.
        items: [
          BottomNavigationBarItem(
            icon: LindaIcon(
              'chat',
              size: 24,
              color: _tab == 0 ? null : LindaTheme.mutedFor(context),
            ),
            label: 'Chat',
          ),
          BottomNavigationBarItem(
            icon: LindaIcon(
              'tasks',
              size: 24,
              color: _tab == 1 ? null : LindaTheme.mutedFor(context),
            ),
            label: 'Tasks',
          ),
          BottomNavigationBarItem(
            icon: LindaIcon(
              'gear',
              size: 24,
              color: _tab == 2 ? null : LindaTheme.mutedFor(context),
            ),
            label: 'Settings',
          ),
          BottomNavigationBarItem(
            icon: LindaIcon(
              'pulse',
              size: 24,
              color: _tab == 3 ? null : LindaTheme.mutedFor(context),
            ),
            label: 'Status',
          ),
        ],
      ),
    );
  }
}

/// The welcome tour: four short steps (chat, browser panel,
/// connections, settings). Shown once on first run; reopen from
/// Settings → Help. Finishing or skipping marks it done.
class _WelcomeTourDialog extends StatefulWidget {
  const _WelcomeTourDialog();

  @override
  State<_WelcomeTourDialog> createState() => _WelcomeTourDialogState();
}

class _WelcomeTourDialogState extends State<_WelcomeTourDialog> {
  static const _steps = [
    (
      '1. Chat with Linda',
      'Type what you need in the composer at the bottom. Linda plans '
          'the work and does it — you watch each step live in the '
          'Live steps panel.',
    ),
    (
      '2. Browser — live',
      'When Linda opens a website, it shows right here in the chat. '
          'Open browser makes it full screen with tabs and an address '
          'bar; Take control lets you tap and type directly in the '
          'page, and Give back to Linda returns it.',
    ),
    (
      '3. Connections',
      'Settings → Connections shows WhatsApp, Instagram and Gmail — '
          'what is connected right now, and how to connect the rest.',
    ),
    (
      '4. Settings',
      'Settings holds the brain provider + key, model, dark mode, '
          'text size and notifications. Your saved key stays masked '
          'until you tap View.',
    ),
  ];

  int _step = 0;

  @override
  Widget build(BuildContext context) {
    final step = _steps[_step];
    final last = _step == _steps.length - 1;
    return AlertDialog(
      title: const Text('Welcome to Linda'),
      content: Column(
        mainAxisSize: MainAxisSize.min,
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Text(
            step.$1,
            style: const TextStyle(fontSize: 16, fontWeight: FontWeight.w700),
          ),
          const SizedBox(height: 6),
          Text(step.$2),
          const SizedBox(height: 14),
          Row(
            children: [
              for (var i = 0; i < _steps.length; i++)
                AnimatedContainer(
                  duration: const Duration(milliseconds: 250),
                  curve: Curves.easeOut,
                  width: i == _step ? 20 : 8,
                  height: 8,
                  margin: const EdgeInsets.only(right: 6),
                  decoration: BoxDecoration(
                    borderRadius: BorderRadius.circular(999),
                    color: i == _step
                        ? LindaTheme.accent
                        : LindaTheme.accent.withValues(alpha: 0.3),
                  ),
                ),
            ],
          ),
        ],
      ),
      actions: [
        TextButton(
          onPressed: () => Navigator.of(context).pop(),
          child: const Text('Skip tour'),
        ),
        if (_step > 0)
          TextButton(
            onPressed: () => setState(() => _step--),
            child: const Text('Back'),
          ),
        FilledButton(
          onPressed: () {
            if (last) {
              Navigator.of(context).pop();
            } else {
              setState(() => _step++);
            }
          },
          child: Text(last ? 'Done' : 'Next'),
        ),
      ],
    );
  }
}
