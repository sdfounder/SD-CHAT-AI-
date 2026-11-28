import 'dart:async';
import 'dart:math' as math;

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';

import '../../../core/services/live_voice/live_voice_models.dart';
import '../../../core/services/live_voice/live_voice_service.dart';
import '../../../core/theme/sd_chat_palette_extension.dart';
import '../../../core/theme/sd_chat_tokens.dart';
import '../widgets/live_voice_controls.dart';
import '../widgets/live_voice_orb.dart';
import '../widgets/live_voice_transcript_panel.dart';

/// Dedicated immersive Live Voice conversation screen for SD CHAT AI.
class LiveVoiceScreen extends StatefulWidget {
  const LiveVoiceScreen({
    super.key,
    this.liveVoiceService,
    this.conversationId,
    this.language = 'fr',
    this.autoStart = true,
  });

  final LiveVoiceService? liveVoiceService;
  final String? conversationId;
  final String? language;
  final bool autoStart;

  @override
  State<LiveVoiceScreen> createState() => _LiveVoiceScreenState();
}

class _LiveVoiceScreenState extends State<LiveVoiceScreen> {
  late final LiveVoiceService _service;
  late final bool _ownsService;
  bool _actionInFlight = false;
  bool _closing = false;

  @override
  void initState() {
    super.initState();
    _ownsService = widget.liveVoiceService == null;
    _service = widget.liveVoiceService ?? LiveVoiceService();
    _service.addListener(_onServiceChanged);

    if (widget.autoStart) {
      WidgetsBinding.instance.addPostFrameCallback((_) {
        if (!mounted) return;
        unawaited(
          _service.startSession(
            language: widget.language,
            conversationId: widget.conversationId,
          ),
        );
      });
    }
  }

  void _onServiceChanged() {
    if (!mounted) return;
    setState(() {});
  }

  Future<void> _handleToggleMute() async {
    if (_actionInFlight || _closing) return;
    _actionInFlight = true;
    try {
      await _service.toggleMute();
    } finally {
      _actionInFlight = false;
    }
  }

  Future<void> _handleInterrupt() async {
    if (_actionInFlight || _closing) return;
    _actionInFlight = true;
    try {
      await _service.interrupt();
    } finally {
      _actionInFlight = false;
    }
  }

  Future<void> _handleRetry() async {
    if (_actionInFlight || _closing) return;
    _actionInFlight = true;
    try {
      await _service.startSession(
        language: widget.language,
        conversationId: widget.conversationId,
      );
    } finally {
      _actionInFlight = false;
    }
  }

  Future<void> _handleClose() async {
    if (_closing) return;
    _closing = true;
    if (mounted) {
      Navigator.of(context).pop();
    }
    await _service.endSession(reason: 'user_closed');
  }

  @override
  void dispose() {
    _service.removeListener(_onServiceChanged);
    if (_service.isActive) {
      unawaited(_service.endSession(reason: 'screen_disposed'));
    }
    if (_ownsService) {
      _service.dispose();
    }
    super.dispose();
  }

  String _statusHeadline() {
    if (_service.isMuted && _service.isActive) {
      return 'Microphone désactivé.';
    }
    return switch (_service.state) {
      LiveVoiceState.connecting => 'Connexion à SD CHAT AI…',
      LiveVoiceState.ready => 'Prêt — Je vous écoute…',
      LiveVoiceState.listening => 'Je vous écoute…',
      LiveVoiceState.thinking => 'Je réfléchis…',
      LiveVoiceState.speaking => 'Je parle…',
      LiveVoiceState.reconnecting => 'Reconnexion…',
      LiveVoiceState.error => 'Connexion interrompue',
      LiveVoiceState.ended => 'Conversation terminée.',
      LiveVoiceState.idle => 'Mode Live Voice prêt',
    };
  }

  String _connectionBadgeText() {
    return switch (_service.state) {
      LiveVoiceState.connecting => 'Connexion…',
      LiveVoiceState.reconnecting => 'Reconnexion…',
      LiveVoiceState.ready ||
      LiveVoiceState.listening ||
      LiveVoiceState.thinking ||
      LiveVoiceState.speaking =>
        'Connecté',
      LiveVoiceState.error => 'Erreur',
      LiveVoiceState.ended || LiveVoiceState.idle => 'Hors ligne',
    };
  }

  @override
  Widget build(BuildContext context) {
    final colors = context.sdColors;
    final isDark = context.isDarkMode;

    return PopScope(
      canPop: false,
      onPopInvokedWithResult: (didPop, _) {
        if (!didPop) {
          unawaited(_handleClose());
        }
      },
      child: Scaffold(
        backgroundColor: colors.background,
        body: Container(
          decoration: BoxDecoration(
            gradient: RadialGradient(
              center: const Alignment(0, -0.35),
              radius: 1.15,
              colors: <Color>[
                colors.accent.withValues(alpha: isDark ? 0.14 : 0.08),
                colors.background,
              ],
            ),
          ),
          child: SafeArea(
            child: Center(
              child: ConstrainedBox(
                constraints: const BoxConstraints(
                  maxWidth: SDBreakpoints.contentMaxWidth,
                ),
                child: LayoutBuilder(
                  builder: (context, constraints) {
                    final orbSize = math.min(
                      184.0,
                      math.max(112.0, constraints.maxHeight * 0.24),
                    );

                    return Column(
                      children: [
                        _buildTopBar(colors),
                        _buildStatusPills(colors),
                        SizedBox(height: constraints.maxHeight < 640 ? 8 : 16),
                        LiveVoiceOrb(
                          state: _service.state,
                          isMuted: _service.isMuted,
                          isSpeakingAudio:
                              _service.playbackService.isPlaying ||
                                  _service.state == LiveVoiceState.speaking,
                          size: orbSize,
                        ),
                        const SizedBox(height: SDSpacing.md),
                        Padding(
                          padding: const EdgeInsets.symmetric(
                            horizontal: SDSpacing.lg,
                          ),
                          child: Text(
                            _statusHeadline(),
                            textAlign: TextAlign.center,
                            style: TextStyle(
                              color: _service.state == LiveVoiceState.error
                                  ? colors.error
                                  : colors.textPrimary,
                              fontSize: 19,
                              fontWeight: FontWeight.w600,
                              letterSpacing: -0.2,
                            ),
                          ),
                        ),
                        if (_service.errorMessage != null &&
                            _service.state == LiveVoiceState.error) ...[
                          const SizedBox(height: SDSpacing.xs),
                          Padding(
                            padding: const EdgeInsets.symmetric(
                              horizontal: SDSpacing.xl,
                            ),
                            child: Text(
                              _service.errorMessage!,
                              textAlign: TextAlign.center,
                              maxLines: 2,
                              overflow: TextOverflow.ellipsis,
                              style: TextStyle(
                                color: colors.textSecondary,
                                fontSize: 13,
                              ),
                            ),
                          ),
                          const SizedBox(height: SDSpacing.sm),
                          TextButton.icon(
                            onPressed: _handleRetry,
                            icon: Icon(
                              Icons.refresh_rounded,
                              size: 18,
                              color: colors.accent,
                            ),
                            label: Text(
                              'Réessayer',
                              style: TextStyle(
                                color: colors.accent,
                                fontWeight: FontWeight.w600,
                              ),
                            ),
                          ),
                        ],
                        const SizedBox(height: SDSpacing.sm),
                        Expanded(
                          child: LiveVoiceTranscriptPanel(
                            transcripts: _service.transcripts,
                            partialUserTranscript:
                                _service.partialUserTranscript,
                            partialAssistantTranscript:
                                _service.partialAssistantTranscript,
                          ),
                        ),
                        LiveVoiceControls(
                          state: _service.state,
                          isMuted: _service.isMuted,
                          isBusy: _actionInFlight || _closing,
                          onToggleMute: _handleToggleMute,
                          onInterrupt: _handleInterrupt,
                          onEndSession: _handleClose,
                        ),
                      ],
                    );
                  },
                ),
              ),
            ),
          ),
        ),
      ),
    );
  }

  Widget _buildTopBar(SDChatPaletteExtension colors) {
    return Padding(
      padding: const EdgeInsets.fromLTRB(
        SDSpacing.lg,
        SDSpacing.sm,
        SDSpacing.md,
        SDSpacing.xs,
      ),
      child: Row(
        children: [
          Container(
            padding: const EdgeInsets.symmetric(
              horizontal: SDSpacing.md,
              vertical: 6,
            ),
            decoration: BoxDecoration(
              color: colors.surfaceHighlight.withValues(alpha: 0.75),
              borderRadius: BorderRadius.circular(SDRadius.pill),
              border: Border.all(color: colors.borderMedium, width: 0.8),
            ),
            child: Row(
              mainAxisSize: MainAxisSize.min,
              children: [
                Icon(Icons.graphic_eq_rounded, size: 15, color: colors.accent),
                const SizedBox(width: 6),
                Text(
                  'SD Live Voice',
                  style: TextStyle(
                    color: colors.textPrimary,
                    fontSize: 12.5,
                    fontWeight: FontWeight.w600,
                  ),
                ),
              ],
            ),
          ),
          const Spacer(),
          Semantics(
            button: true,
            label: 'Fermer Live Voice',
            child: IconButton(
              icon: Icon(Icons.close_rounded, color: colors.textSecondary),
              tooltip: 'Fermer',
              onPressed: () {
                HapticFeedback.lightImpact();
                _handleClose();
              },
            ),
          ),
        ],
      ),
    );
  }

  Widget _buildStatusPills(SDChatPaletteExtension colors) {
    final quota = _service.quota;
    final micLabel = _service.isMuted
        ? 'Micro muet'
        : (_service.isActive ? 'Micro actif' : 'Micro coupé');
    final isConnected = _service.state == LiveVoiceState.ready ||
        _service.state == LiveVoiceState.listening ||
        _service.state == LiveVoiceState.thinking ||
        _service.state == LiveVoiceState.speaking;

    return Padding(
      padding: const EdgeInsets.symmetric(horizontal: SDSpacing.lg),
      child: Wrap(
        spacing: SDSpacing.sm,
        runSpacing: SDSpacing.xs,
        alignment: WrapAlignment.center,
        children: [
          _StatusChip(
            label: _connectionBadgeText(),
            color: _service.state == LiveVoiceState.error
                ? colors.error
                : (isConnected ? colors.success : colors.textMuted),
          ),
          _StatusChip(
            label: micLabel,
            color: _service.isMuted
                ? colors.warning
                : (_service.isActive ? colors.accent : colors.textMuted),
          ),
          if (_service.state == LiveVoiceState.speaking)
            _StatusChip(
              label: 'Audio IA actif',
              color: colors.accent,
            ),
          if (quota != null)
            _StatusChip(
              label: '${(quota.remainingSeconds / 60).ceil()} min restantes',
              color: colors.textSecondary,
            ),
        ],
      ),
    );
  }
}

class _StatusChip extends StatelessWidget {
  const _StatusChip({
    required this.label,
    required this.color,
  });

  final String label;
  final Color color;

  @override
  Widget build(BuildContext context) {
    final colors = context.sdColors;
    return Container(
      padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 4),
      decoration: BoxDecoration(
        color: colors.surface.withValues(alpha: 0.72),
        borderRadius: BorderRadius.circular(SDRadius.pill),
        border: Border.all(color: colors.border, width: 0.7),
      ),
      child: Row(
        mainAxisSize: MainAxisSize.min,
        children: [
          Container(
            width: 6,
            height: 6,
            decoration: BoxDecoration(color: color, shape: BoxShape.circle),
          ),
          const SizedBox(width: 6),
          Text(
            label,
            style: TextStyle(
              color: colors.textSecondary,
              fontSize: 11.5,
              fontWeight: FontWeight.w500,
            ),
          ),
        ],
      ),
    );
  }
}
