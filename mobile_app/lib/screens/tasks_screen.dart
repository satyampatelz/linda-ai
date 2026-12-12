import 'dart:async';

import 'package:flutter/material.dart';

import '../api.dart';
import '../theme.dart';

/// Tasks tab — recent tasks from GET /tasks, tap for detail
/// (steps + result). Pull down to refresh.
class TasksScreen extends StatefulWidget {
  const TasksScreen({required this.api, this.active = true, super.key});

  final ApiClient api;

  /// True while this tab is the visible one. The tab stays alive
  /// in an IndexedStack, so without this the list only ever loaded
  /// once at app start — a task sent in Chat never appeared here
  /// (and the empty screen could not even be pulled to refresh).
  final bool active;

  @override
  State<TasksScreen> createState() => _TasksScreenState();
}

class _TasksScreenState extends State<TasksScreen> {
  List<LindaTask> _tasks = [];
  List<TaskHistoryEntry> _history = [];
  bool _loading = true;
  String? _error;
  int _loadGen = 0; // a slow older load must not overwrite a newer one

  @override
  void initState() {
    super.initState();
    _load();
  }

  @override
  void didUpdateWidget(TasksScreen oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (widget.active && !oldWidget.active) _load();
  }

  Future<void> _load() async {
    final gen = ++_loadGen;
    if (mounted) {
      setState(() {
        // Keep showing the current list during a refresh; the
        // spinner is only for the very first load.
        if (_tasks.isEmpty && _history.isEmpty) _loading = true;
        _error = null;
      });
    }
    try {
      final tasks = await widget.api.getTasks();
      if (!mounted || gen != _loadGen) return;
      setState(() {
        _tasks = tasks;
        _loading = false;
      });
    } catch (e) {
      if (!mounted || gen != _loadGen) return;
      setState(() {
        // With a list already on screen, a failed refresh keeps it
        // instead of replacing it with an error page.
        if (_tasks.isEmpty && _history.isEmpty) _error = e.toString();
        _loading = false;
      });
    }
    // Past tasks: the durable SQLite log (GET /tasks/history) — it
    // survives a server restart, unlike the live list above. A
    // failure here never hides the live tasks; the section is just
    // left out (older servers don't have the endpoint).
    try {
      final history = await widget.api.getTaskHistory();
      if (!mounted || gen != _loadGen) return;
      setState(() => _history = history);
    } catch (_) {
      // leave the section out
    }
  }

  Color _statusColor(BuildContext context, String status) {
    switch (status) {
      case 'done':
        return LindaTheme.green;
      case 'error':
        return LindaTheme.danger;
      case 'running':
      case 'waiting_approval':
        return LindaTheme.accent;
      default:
        return LindaTheme.mutedFor(context);
    }
  }

  String _statusLabel(String status) {
    switch (status) {
      case 'done':
        return 'Done';
      case 'error':
        return 'Error';
      case 'running':
        return 'Running';
      case 'waiting_approval':
        return 'Waiting for approval';
      case 'stopped':
        return 'Stopped';
      default:
        return status;
    }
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
              FilledButton(onPressed: _load, child: const Text('Try again')),
            ],
          ),
        ),
      );
    }
    if (_tasks.isEmpty && _history.isEmpty) {
      // Scrollable so pull-to-refresh works from the empty state too.
      return RefreshIndicator(
        onRefresh: _load,
        child: ListView(
          physics: const AlwaysScrollableScrollPhysics(),
          children: [
            SizedBox(height: MediaQuery.of(context).size.height * 0.3),
            Padding(
              padding: const EdgeInsets.all(24),
              child: Text(
                'No tasks yet.\nAsk for something in Chat — it will show up here.',
                textAlign: TextAlign.center,
                style: TextStyle(color: LindaTheme.mutedFor(context)),
              ),
            ),
          ],
        ),
      );
    }
    return RefreshIndicator(
      onRefresh: _load,
      child: ListView(
        padding: const EdgeInsets.all(12),
        children: [
          if (_tasks.isNotEmpty) ...[
            Padding(
              padding: const EdgeInsets.fromLTRB(4, 4, 4, 8),
              child: Text(
                'Live tasks',
                style: const TextStyle(
                  fontSize: 16,
                  fontWeight: FontWeight.w700,
                ),
              ),
            ),
            ..._tasks.map((t) {
              return Card(
                margin: const EdgeInsets.only(bottom: 10),
                child: ListTile(
                  title: Text(
                    t.message,
                    maxLines: 2,
                    overflow: TextOverflow.ellipsis,
                  ),
                  subtitle: Padding(
                    padding: const EdgeInsets.only(top: 4),
                    child: Text('${t.steps.length} steps'),
                  ),
                  trailing: Container(
                    padding: const EdgeInsets.symmetric(
                      horizontal: 10,
                      vertical: 5,
                    ),
                    decoration: BoxDecoration(
                      color: _statusColor(
                        context,
                        t.status,
                      ).withValues(alpha: 0.12),
                      borderRadius: BorderRadius.circular(999),
                    ),
                    child: Text(
                      _statusLabel(t.status),
                      style: TextStyle(
                        color: _statusColor(context, t.status),
                        fontSize: 12,
                        fontWeight: FontWeight.w600,
                      ),
                    ),
                  ),
                  onTap: () {
                    Navigator.of(context).push(
                      MaterialPageRoute<void>(
                        builder: (_) =>
                            _TaskDetailScreen(api: widget.api, task: t),
                      ),
                    );
                  },
                ),
              );
            }),
          ],
          if (_history.isNotEmpty) ...[
            Padding(
              padding: const EdgeInsets.fromLTRB(4, 12, 4, 8),
              child: Text(
                'Past tasks (saved)',
                style: const TextStyle(
                  fontSize: 16,
                  fontWeight: FontWeight.w700,
                ),
              ),
            ),
            ..._history.map((h) {
              return Card(
                margin: const EdgeInsets.only(bottom: 10),
                child: ListTile(
                  title: Text(
                    h.task,
                    maxLines: 2,
                    overflow: TextOverflow.ellipsis,
                  ),
                  subtitle: Padding(
                    padding: const EdgeInsets.only(top: 4),
                    child: Text(
                      h.result.isNotEmpty ? h.result : 'No result saved.',
                      maxLines: 2,
                      overflow: TextOverflow.ellipsis,
                    ),
                  ),
                  trailing: Container(
                    padding: const EdgeInsets.symmetric(
                      horizontal: 10,
                      vertical: 5,
                    ),
                    decoration: BoxDecoration(
                      color: _statusColor(
                        context,
                        h.status,
                      ).withValues(alpha: 0.12),
                      borderRadius: BorderRadius.circular(999),
                    ),
                    child: Text(
                      _statusLabel(h.status),
                      style: TextStyle(
                        color: _statusColor(context, h.status),
                        fontSize: 12,
                        fontWeight: FontWeight.w600,
                      ),
                    ),
                  ),
                ),
              );
            }),
          ],
        ],
      ),
    );
  }
}

class _TaskDetailScreen extends StatefulWidget {
  const _TaskDetailScreen({required this.api, required this.task});

  final ApiClient api;
  final LindaTask task;

  @override
  State<_TaskDetailScreen> createState() => _TaskDetailScreenState();
}

class _TaskDetailScreenState extends State<_TaskDetailScreen> {
  late LindaTask _task;
  Timer? _timer;
  bool _polling = false;

  @override
  void initState() {
    super.initState();
    _task = widget.task;
    if (!_task.isFinished) {
      // A running task's detail used to be a frozen snapshot —
      // steps/result never arrived until the user went back and
      // reopened it. Poll until it finishes, like the chat does.
      _timer = Timer.periodic(const Duration(seconds: 2), (_) => _poll());
    }
  }

  Future<void> _poll() async {
    if (_polling) return;
    _polling = true;
    try {
      final task = await widget.api.getTask(_task.id);
      if (!mounted) return;
      setState(() => _task = task);
      if (task.isFinished) {
        _timer?.cancel();
        _timer = null;
      }
    } catch (_) {
      // transient — the next tick retries
    } finally {
      _polling = false;
    }
  }

  @override
  void dispose() {
    _timer?.cancel();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final task = _task;
    return Scaffold(
      extendBodyBehindAppBar: true,
      appBar: AppBar(title: const Text('Task detail')),
      body: LindaBackground(
        child: SafeArea(
          child: ListView(
            padding: const EdgeInsets.all(12),
            children: [
              Card(
                child: Padding(
                  padding: const EdgeInsets.all(14),
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Text(
                        'Kaam',
                        style: TextStyle(
                          color: LindaTheme.mutedFor(context),
                          fontSize: 12,
                        ),
                      ),
                      const SizedBox(height: 2),
                      Text(task.message, style: const TextStyle(fontSize: 16)),
                      const SizedBox(height: 10),
                      Text(
                        'Status',
                        style: TextStyle(
                          color: LindaTheme.mutedFor(context),
                          fontSize: 12,
                        ),
                      ),
                      const SizedBox(height: 2),
                      Text(
                        task.status,
                        style: const TextStyle(fontWeight: FontWeight.w600),
                      ),
                      if (task.result != null) ...[
                        const SizedBox(height: 10),
                        Text(
                          'Result',
                          style: TextStyle(
                            color: LindaTheme.mutedFor(context),
                            fontSize: 12,
                          ),
                        ),
                        const SizedBox(height: 2),
                        Text(task.result!),
                      ],
                      if (task.error != null) ...[
                        const SizedBox(height: 10),
                        Text(
                          'Error',
                          style: TextStyle(
                            color: LindaTheme.mutedFor(context),
                            fontSize: 12,
                          ),
                        ),
                        const SizedBox(height: 2),
                        Text(
                          task.error!,
                          style: const TextStyle(color: LindaTheme.danger),
                        ),
                      ],
                    ],
                  ),
                ),
              ),
              const SizedBox(height: 6),
              Padding(
                padding: const EdgeInsets.symmetric(horizontal: 4),
                child: Text(
                  'Steps (${task.steps.length})',
                  style: const TextStyle(
                    fontSize: 16,
                    fontWeight: FontWeight.w700,
                  ),
                ),
              ),
              const SizedBox(height: 8),
              ...task.steps.map(
                (s) => Card(
                  margin: const EdgeInsets.only(bottom: 8),
                  child: Padding(
                    padding: const EdgeInsets.all(11),
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: [
                        Text(
                          '#${s.n} ${s.action}',
                          style: const TextStyle(fontWeight: FontWeight.w600),
                        ),
                        if (s.thought.isNotEmpty) ...[
                          const SizedBox(height: 2),
                          Text(
                            s.thought,
                            style: TextStyle(
                              color: LindaTheme.mutedFor(context),
                              fontSize: 12,
                            ),
                          ),
                        ],
                        if (s.result.isNotEmpty) ...[
                          const SizedBox(height: 6),
                          Text(s.result, style: const TextStyle(fontSize: 12)),
                        ],
                      ],
                    ),
                  ),
                ),
              ),
            ],
          ),
        ),
      ),
    );
  }
}
