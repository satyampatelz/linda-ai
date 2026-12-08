import 'package:flutter/material.dart';

import '../api.dart';
import '../theme.dart';

/// Status tab — one clean panel: server uptime + overall health,
/// model in use, token/config status, connections summary, then the
/// GET /health/detailed checks with Hinglish fix hints. Same sources
/// as the PWA Status panel; nothing is invented — a row is left out
/// when the server doesn't send that value yet.
class StatusScreen extends StatefulWidget {
  const StatusScreen({required this.api, this.refreshToken = 0, super.key});

  final ApiClient api;
  final int refreshToken;

  @override
  State<StatusScreen> createState() => _StatusScreenState();
}

class _StatusScreenState extends State<StatusScreen> {
  HealthDetailed? _detailed;
  AppSettings? _settings;
  List<ConnectionStatus> _connections = [];
  bool _connectionsFailed = false;
  bool _loading = true;
  String? _error;

  @override
  void initState() {
    super.initState();
    _load();
  }

  @override
  void didUpdateWidget(covariant StatusScreen oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (oldWidget.refreshToken != widget.refreshToken) _load();
  }

  Future<void> _load() async {
    setState(() {
      _loading = true;
      _error = null;
    });
    HealthDetailed? detailed;
    AppSettings? settings;
    List<ConnectionStatus> connections = [];
    var connectionsFailed = false;
    try {
      detailed = await widget.api.getHealthDetailed();
    } catch (e) {
      if (!mounted) return;
      setState(() {
        _error = e.toString();
        _loading = false;
      });
      return;
    }
    // Settings + connections are extra sections — if either fails,
    // that section shows "Couldn't load" instead of failing the
    // whole panel.
    try {
      settings = await widget.api.getSettings();
    } catch (_) {
      settings = null;
    }
    try {
      connections = await widget.api.getConnections();
    } catch (_) {
      connectionsFailed = true;
    }
    if (!mounted) return;
    setState(() {
      _detailed = detailed;
      _settings = settings;
      _connections = connections;
      _connectionsFailed = connectionsFailed;
      _loading = false;
    });
  }

  /// Custom status icon name (v0.5): a filled circle + white glyph.
  String _iconFor(String status) {
    switch (status) {
      case 'ok':
        return 'check';
      case 'fail':
        return 'error';
      default:
        return 'skip';
    }
  }

  /// 3661 seconds -> "1h 1m" (days -> "2d 3h", under a minute -> "45s").
  String _formatUptime(int seconds) {
    final d = Duration(seconds: seconds);
    if (d.inDays > 0) return '${d.inDays}d ${d.inHours % 24}h';
    if (d.inHours > 0) return '${d.inHours}h ${d.inMinutes % 60}m';
    if (d.inMinutes > 0) return '${d.inMinutes}m';
    return '${d.inSeconds}s';
  }

  Widget _sectionTitle(String title) {
    return Padding(
      padding: const EdgeInsets.only(top: 14, bottom: 6),
      child: Text(
        title,
        style: const TextStyle(fontSize: 13, fontWeight: FontWeight.w700),
      ),
    );
  }

  Widget _row(String label, String value) {
    return Padding(
      padding: const EdgeInsets.symmetric(vertical: 3),
      child: Row(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Expanded(
            child: Text(
              label,
              style: TextStyle(color: LindaTheme.mutedFor(context)),
            ),
          ),
          const SizedBox(width: 12),
          Flexible(
            child: Text(
              value,
              textAlign: TextAlign.right,
              style: const TextStyle(fontWeight: FontWeight.w600),
            ),
          ),
        ],
      ),
    );
  }

  /// One Connections summary row: name + status pill.
  Widget _connectionRow(ConnectionStatus c) {
    final Color pillBg;
    final Color pillFg;
    final String pillLabel;
    switch (c.status) {
      case 'connected':
        pillBg = LindaTheme.isDark(context) ? const Color(0xFF14532D) : const Color(0xFFD1FAE5);
        pillFg = LindaTheme.green;
        pillLabel = 'Connected';
      case 'incomplete':
        pillBg = LindaTheme.isDark(context) ? const Color(0xFF451A03) : const Color(0xFFFEF3C7);
        pillFg = LindaTheme.amber;
        pillLabel = 'Setup incomplete';
      default:
        pillBg = LindaTheme.isDark(context)
            ? const Color(0xFF0A2E22)
            : const Color(0xFFEEF8F1);
        pillFg = LindaTheme.mutedFor(context);
        pillLabel = 'Not connected';
    }
    return Padding(
      padding: const EdgeInsets.symmetric(vertical: 3),
      child: Row(
        children: [
          Expanded(
            child: Text(
              c.name,
              style: TextStyle(color: LindaTheme.mutedFor(context)),
            ),
          ),
          Container(
            padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 4),
            decoration: BoxDecoration(
              color: pillBg,
              borderRadius: BorderRadius.circular(999),
            ),
            child: Text(
              pillLabel,
              style: TextStyle(
                fontSize: 11,
                fontWeight: FontWeight.w600,
                color: pillFg,
              ),
            ),
          ),
        ],
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    if (_loading) {
      return const Center(child: CircularProgressIndicator());
    }
    if (_error != null) {
      return Center(
        child: Padding(
          padding: const EdgeInsets.all(24),
          child: Column(
            mainAxisSize: MainAxisSize.min,
            children: [
              Text(_error!, textAlign: TextAlign.center),
              const SizedBox(height: 12),
              FilledButton(
                onPressed: _load,
                child: const Text('Try again'),
              ),
            ],
          ),
        ),
      );
    }
    final detailed = _detailed!;
    final allOk = detailed.allOk;
    final settings = _settings;
    final dark = LindaTheme.isDark(context);
    return RefreshIndicator(
      onRefresh: _load,
      child: ListView(
        padding: const EdgeInsets.all(12),
        children: [
          Card(
            child: Padding(
              padding: const EdgeInsets.all(14),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Row(
                    children: [
                      LindaIcon(allOk ? 'check' : 'error', size: 22),
                      const SizedBox(width: 8),
                      Expanded(
                        child: Text(
                          allOk
                              ? 'Linda is ready'
                              : 'Some checks failed',
                          style: const TextStyle(
                            fontSize: 16,
                            fontWeight: FontWeight.w700,
                          ),
                        ),
                      ),
                    ],
                  ),
                  const SizedBox(height: 4),
                  Text(
                    allOk
                        ? 'Everything looks good.'
                        : 'Each failed check shows its fix below.',
                    style: TextStyle(color: LindaTheme.mutedFor(context)),
                  ),
                  _sectionTitle('Server'),
                  if (detailed.uptimeSeconds != null)
                    _row(
                      'Uptime',
                      _formatUptime(detailed.uptimeSeconds!),
                    ),
                  _row(
                    'Health',
                    allOk ? 'All checks passing' : 'Some checks failing',
                  ),
                  _sectionTitle('Model'),
                  _row(
                    'Brain',
                    settings == null
                        ? "Couldn't load"
                        : (settings.model.isNotEmpty
                            ? '${settings.providerLabel} (${settings.model})'
                            : settings.providerLabel),
                  ),
                  _row(
                    '${settings?.providerLabel ?? 'Brain'} key',
                    settings == null
                        ? "Couldn't load"
                        : settings.keySet
                        ? 'Set (${settings.keyMasked})'
                        : 'Not set',
                  ),
                  _sectionTitle('Config'),
                  _row(
                    'Approval mode',
                    settings == null
                        ? "Couldn't load"
                        : settings.approvalMode == 'ask'
                        ? 'Ask before push/submit'
                        : 'Auto',
                  ),
                  _row(
                    'Max steps per task',
                    settings == null
                        ? "Couldn't load"
                        : settings.maxAgentSteps.toString(),
                  ),
                  _row(
                    'Browser',
                    settings == null
                        ? "Couldn't load"
                        : settings.browserHeadless
                        ? 'Headless'
                        : 'Visible',
                  ),
                  _sectionTitle('Connections'),
                  if (_connectionsFailed)
                    Text(
                      "Couldn't load connections — is the server running?",
                      style: TextStyle(
                        color: LindaTheme.mutedFor(context),
                        fontSize: 13,
                      ),
                    )
                  else if (_connections.isEmpty)
                    Text(
                      'No connections configured yet.',
                      style: TextStyle(
                        color: LindaTheme.mutedFor(context),
                        fontSize: 13,
                      ),
                    )
                  else
                    ..._connections.map(_connectionRow),
                  _sectionTitle('Health checks'),
                  if (detailed.checks.isEmpty)
                    Text(
                      'No checks reported.',
                      style: TextStyle(
                        color: LindaTheme.mutedFor(context),
                        fontSize: 13,
                      ),
                    )
                  else
                    ...detailed.checks.map(
                      (c) => Padding(
                        padding: const EdgeInsets.symmetric(vertical: 5),
                        child: Column(
                          crossAxisAlignment: CrossAxisAlignment.start,
                          children: [
                            Row(
                              children: [
                                LindaIcon(_iconFor(c.status), size: 20),
                                const SizedBox(width: 8),
                                Expanded(
                                  child: Text(
                                    c.label,
                                    style: const TextStyle(
                                      fontWeight: FontWeight.w600,
                                    ),
                                  ),
                                ),
                              ],
                            ),
                            if (c.detail.isNotEmpty) ...[
                              const SizedBox(height: 4),
                              Padding(
                                padding: const EdgeInsets.only(left: 28),
                                child: Text(
                                  c.detail,
                                  style: TextStyle(
                                    color: LindaTheme.mutedFor(context),
                                    fontSize: 12,
                                  ),
                                ),
                              ),
                            ],
                            if (c.status == 'fail' && c.hint.isNotEmpty) ...[
                              const SizedBox(height: 8),
                              Container(
                                width: double.infinity,
                                padding: const EdgeInsets.all(8),
                                decoration: BoxDecoration(
                                  color: dark
                                      ? const Color(0xFF3A2F10)
                                      : const Color(0xFFFEF3C7),
                                  borderRadius: BorderRadius.circular(8),
                                ),
                                child: Text(
                                  'Fix: ${c.hint}',
                                  style: const TextStyle(fontSize: 12),
                                ),
                              ),
                            ],
                          ],
                        ),
                      ),
                    ),
                ],
              ),
            ),
          ),
          const SizedBox(height: 8),
          FilledButton.icon(
            onPressed: _load,
            icon: const LindaIcon('refresh', size: 18, color: Colors.white),
            label: const Text('Check again'),
          ),
        ],
      ),
    );
  }
}
