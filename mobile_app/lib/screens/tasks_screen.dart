import 'package:flutter/material.dart';

import '../api.dart';
import '../theme.dart';

/// Tasks tab — recent tasks from GET /tasks, tap for detail
/// (steps + result). Pull down to refresh.
class TasksScreen extends StatefulWidget {
  const TasksScreen({required this.api, this.refreshToken = 0, super.key});

  final ApiClient api;
  final int refreshToken;

  @override
  State<TasksScreen> createState() => _TasksScreenState();
}

class _TasksScreenState extends State<TasksScreen> {
  List<LindaTask> _tasks = [];
  List<TaskHistoryEntry> _history = [];
  bool _loading = true;
  String? _error;

  @override
  void initState() {
    super.initState();
    _load();
  }

  @override
  void didUpdateWidget(covariant TasksScreen oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (oldWidget.refreshToken != widget.refreshToken) _load();
  }

  Future<void> _load() async {
    setState(() {
      _loading = true;
      _error = null;
    });
    try {
      final tasks = await widget.api.getTasks();
      if (!mounted) return;
      setState(() {
        _tasks = tasks;
        _loading = false;
      });
    } catch (e) {
      if (!mounted) return;
      setState(() {
        _error = e.toString();
        _loading = false;
      });
    }
    // Past tasks: the durable SQLite log (GET /tasks/history) — it
    // survives a server restart, unlike the live list above. A
    // failure here never hides the live tasks; the section is just
    // left out (older servers don't have the endpoint).
    try {
      final history = await widget.api.getTaskHistory();
      if (!mounted) return;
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
              FilledButton(
                onPressed: _load,
                child: const Text('Try again'),
              ),
            ],
          ),
        ),
      );
    }
    if (_tasks.isEmpty && _history.isEmpty) {
      return RefreshIndicator(
        onRefresh: _load,
        child: ListView(
          physics: const AlwaysScrollableScrollPhysics(),
          children: [
            SizedBox(height: MediaQuery.of(context).size.height * 0.35),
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
                    Navigator.of(context)
                        .push(
                          MaterialPageRoute<bool>(
                            builder: (_) => _TaskDetailScreen(
                              task: t,
                              api: widget.api,
                            ),
                          ),
                        )
                        .then((resumed) {
                      if (resumed == true) _load();
                    });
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
  const _TaskDetailScreen({required this.task, required this.api});

  final LindaTask task;
  final ApiClient api;

  @override
  State<_TaskDetailScreen> createState() => _TaskDetailScreenState();
}

class _TaskDetailScreenState extends State<_TaskDetailScreen> {
  bool _resuming = false;

  /// Resume this stopped task from where it stopped, then go back
  /// to the list (it refreshes and shows the task running again).
  Future<void> _resume() async {
    setState(() => _resuming = true);
    try {
      await widget.api.resumeTask(widget.task.id);
      if (!mounted) return;
      ScaffoldMessenger.of(context).showSnackBar(
        const SnackBar(
          content: Text('Resuming from where it stopped…'),
        ),
      );
      Navigator.of(context).pop(true);
    } catch (e) {
      if (!mounted) return;
      setState(() => _resuming = false);
      ScaffoldMessenger.of(context).showSnackBar(
        SnackBar(content: Text(e.toString())),
      );
    }
  }

  @override
  Widget build(BuildContext context) {
    final task = widget.task;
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
                      // Resume only shows on a stopped task — it picks
                      // the work up from where it stopped.
                      if (task.status == 'stopped') ...[
                        const SizedBox(height: 12),
                        FilledButton(
                          onPressed: _resuming ? null : _resume,
                          child: _resuming
                              ? const SizedBox(
                                  width: 16,
                                  height: 16,
                                  child: CircularProgressIndicator(
                                    strokeWidth: 2,
                                  ),
                                )
                              : const Text('Resume'),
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
