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

  @override
  void initState() {
    super.initState();
    _loadConfig();
  }

  Future<void> _loadConfig() async {
    final config = await ServerConfig.load();
    final darkMode = await ThemePrefs.loadDarkMode();
    if (!mounted) return;
    setState(() {
      _config = config;
      _api = ApiClient(config);
      _darkMode = darkMode;
    });
  }

  Future<void> _setDarkMode(bool value) async {
    setState(() => _darkMode = value);
    await ThemePrefs.saveDarkMode(value);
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
    required this.onConfigChanged,
    super.key,
  });

  final ApiClient api;
  final ServerConfig config;
  final bool darkMode;
  final void Function(bool darkMode) onThemeChanged;
  final void Function(ServerConfig config) onConfigChanged;

  @override
  State<HomeScreen> createState() => _HomeScreenState();
}

class _HomeScreenState extends State<HomeScreen> {
  int _tab = 0;
  bool _online = false;
  Timer? _healthTimer;

  @override
  void initState() {
    super.initState();
    _refreshHealth();
    _healthTimer = Timer.periodic(const Duration(seconds: 30), (_) {
      _refreshHealth();
    });
  }

  @override
  void dispose() {
    _healthTimer?.cancel();
    super.dispose();
  }

  Future<void> _refreshHealth() async {
    try {
      await widget.api.getHealth();
      if (!mounted) return;
      // Premium header: "Gemini • Online" under the name while the
      // server answers; the green Ready pill shows the same state.
      setState(() {
        _online = true;
      });
    } catch (_) {
      if (!mounted) return;
      setState(() {
        _online = false;
      });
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
                    'Gemini • Online',
                    style: TextStyle(
                      fontSize: 11,
                      fontWeight: FontWeight.w400,
                      color: LindaTheme.mutedFor(context),
                    ),
                  ),
                ],
              ),
            ),
            Container(
              padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 5),
              decoration: BoxDecoration(
                color: _online
                    ? const Color(0xFFDCFCE7)
                    : LindaTheme.glassStrongFor(context),
                borderRadius: BorderRadius.circular(999),
                border: Border.all(
                  color: _online
                      ? const Color(0xFFBBF7D0)
                      : LindaTheme.borderFor(context),
                ),
              ),
              child: Text(
                _online ? '● Ready' : '● Offline',
                style: TextStyle(
                  fontSize: 12,
                  fontWeight: FontWeight.w600,
                  color: _online ? LindaTheme.green : LindaTheme.danger,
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
              ChatScreen(api: widget.api, onAuthError: _onAuthError),
              TasksScreen(api: widget.api),
              SettingsScreen(
                api: widget.api,
                config: widget.config,
                darkMode: widget.darkMode,
                onThemeChanged: widget.onThemeChanged,
                onConfigChanged: (config) {
                  widget.onConfigChanged(config);
                  _refreshHealth();
                },
                onOpenChat: () => setState(() => _tab = 0),
              ),
              StatusScreen(api: widget.api),
            ],
          ),
        ),
      ),
      bottomNavigationBar: BottomNavigationBar(
        currentIndex: _tab,
        onTap: (i) => setState(() => _tab = i),
        type: BottomNavigationBarType.fixed,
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
