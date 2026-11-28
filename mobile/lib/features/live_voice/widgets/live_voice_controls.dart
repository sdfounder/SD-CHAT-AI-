import 'package:flutter/material.dart';
import 'package:flutter/services.dart';

import '../../../core/services/live_voice/live_voice_models.dart';
import '../../../core/theme/sd_chat_palette_extension.dart';
import '../../../core/theme/sd_chat_tokens.dart';

/// Ergonomic audio controls for [LiveVoiceScreen]: mute/unmute, interrupt, end.
class LiveVoiceControls extends StatelessWidget {
  const LiveVoiceControls({
    super.key,
    required this.state,
    required this.isMuted,
    required this.isBusy,
    required this.onToggleMute,
    required this.onInterrupt,
    required this.onEndSession,
  });

  final LiveVoiceState state;
  final bool isMuted;
  final bool isBusy;
  final VoidCallback onToggleMute;
  final VoidCallback onInterrupt;
  final VoidCallback onEndSession;

  @override
  Widget build(BuildContext context) {
    final colors = context.sdColors;
    final isActive = state != LiveVoiceState.idle &&
        state != LiveVoiceState.error &&
        state != LiveVoiceState.ended;
    final canInterrupt = isActive &&
        (state == LiveVoiceState.speaking || state == LiveVoiceState.thinking);

    return Padding(
      padding: const EdgeInsets.fromLTRB(
        SDSpacing.lg,
        SDSpacing.sm,
        SDSpacing.lg,
        SDSpacing.lg,
      ),
      child: Row(
        mainAxisAlignment: MainAxisAlignment.spaceEvenly,
        children: [
          Expanded(
            child: _ControlActionButton(
              icon: isMuted ? Icons.mic_off_rounded : Icons.mic_rounded,
              label: isMuted ? 'Réactiver' : 'Muet',
              tooltip:
                  isMuted ? 'Réactiver le microphone' : 'Couper le microphone',
              semanticLabel:
                  isMuted ? 'Réactiver le microphone' : 'Couper le microphone',
              backgroundColor:
                  isMuted ? colors.accentDim : colors.surfaceHighlight,
              foregroundColor: isMuted ? colors.accent : colors.textPrimary,
              borderColor: isMuted ? colors.accent : colors.borderMedium,
              enabled: isActive && !isBusy,
              onTap: () {
                HapticFeedback.selectionClick();
                onToggleMute();
              },
            ),
          ),
          Expanded(
            child: _ControlActionButton(
              icon: Icons.front_hand_rounded,
              label: 'Interrompre',
              tooltip: 'Interrompre la réponse IA',
              semanticLabel: 'Interrompre la réponse IA',
              backgroundColor:
                  canInterrupt ? colors.accentDim : colors.surfaceHighlight,
              foregroundColor:
                  canInterrupt ? colors.accent : colors.textMuted,
              borderColor: canInterrupt ? colors.accent : colors.border,
              enabled: canInterrupt && !isBusy,
              onTap: () {
                HapticFeedback.lightImpact();
                onInterrupt();
              },
            ),
          ),
          Expanded(
            child: _ControlActionButton(
              icon: Icons.call_end_rounded,
              label: 'Terminer',
              tooltip: 'Terminer la session vocale',
              semanticLabel: 'Terminer la session vocale',
              backgroundColor: colors.error,
              foregroundColor: Colors.white,
              borderColor: colors.error,
              enabled: !isBusy,
              isPrimaryDanger: true,
              onTap: () {
                HapticFeedback.mediumImpact();
                onEndSession();
              },
            ),
          ),
        ],
      ),
    );
  }
}

class _ControlActionButton extends StatelessWidget {
  const _ControlActionButton({
    required this.icon,
    required this.label,
    required this.tooltip,
    required this.semanticLabel,
    required this.backgroundColor,
    required this.foregroundColor,
    required this.borderColor,
    required this.enabled,
    required this.onTap,
    this.isPrimaryDanger = false,
  });

  final IconData icon;
  final String label;
  final String tooltip;
  final String semanticLabel;
  final Color backgroundColor;
  final Color foregroundColor;
  final Color borderColor;
  final bool enabled;
  final VoidCallback onTap;
  final bool isPrimaryDanger;

  @override
  Widget build(BuildContext context) {
    final colors = context.sdColors;
    final buttonSize = isPrimaryDanger ? 62.0 : 56.0;

    return Semantics(
      button: true,
      enabled: enabled,
      label: semanticLabel,
      child: Column(
        mainAxisSize: MainAxisSize.min,
        children: [
          Tooltip(
            message: tooltip,
            child: Material(
              color: enabled
                  ? backgroundColor
                  : colors.surface.withValues(alpha: 0.5),
              shape: CircleBorder(
                side: BorderSide(
                  color: enabled
                      ? borderColor
                      : colors.border.withValues(alpha: 0.5),
                  width: 1.1,
                ),
              ),
              child: InkWell(
                onTap: enabled ? onTap : null,
                customBorder: const CircleBorder(),
                child: SizedBox(
                  width: buttonSize,
                  height: buttonSize,
                  child: Icon(
                    icon,
                    size: isPrimaryDanger ? 26 : 23,
                    color: enabled ? foregroundColor : colors.textMuted,
                  ),
                ),
              ),
            ),
          ),
          const SizedBox(height: 6),
          Text(
            label,
            style: TextStyle(
              color: enabled ? colors.textSecondary : colors.textMuted,
              fontSize: 12,
              fontWeight: FontWeight.w500,
            ),
          ),
        ],
      ),
    );
  }
}
