import 'package:flutter/material.dart';

import '../../../core/services/live_voice/live_voice_models.dart';
import '../../../core/theme/sd_chat_palette_extension.dart';
import '../../../core/theme/sd_chat_tokens.dart';

/// Displays real-time finalized and partial transcripts from [LiveVoiceService].
class LiveVoiceTranscriptPanel extends StatefulWidget {
  const LiveVoiceTranscriptPanel({
    super.key,
    required this.transcripts,
    this.partialUserTranscript = '',
    this.partialAssistantTranscript = '',
  });

  final List<LiveVoiceTranscript> transcripts;
  final String partialUserTranscript;
  final String partialAssistantTranscript;

  @override
  State<LiveVoiceTranscriptPanel> createState() =>
      _LiveVoiceTranscriptPanelState();
}

class _LiveVoiceTranscriptPanelState extends State<LiveVoiceTranscriptPanel> {
  final ScrollController _scrollController = ScrollController();

  @override
  void didUpdateWidget(covariant LiveVoiceTranscriptPanel oldWidget) {
    super.didUpdateWidget(oldWidget);
    final changed = oldWidget.transcripts.length != widget.transcripts.length ||
        oldWidget.partialUserTranscript != widget.partialUserTranscript ||
        oldWidget.partialAssistantTranscript !=
            widget.partialAssistantTranscript;
    if (changed) {
      WidgetsBinding.instance.addPostFrameCallback((_) {
        if (!mounted || !_scrollController.hasClients) return;
        final maxScroll = _scrollController.position.maxScrollExtent;
        if (context.sdReduceMotion) {
          _scrollController.jumpTo(maxScroll);
        } else {
          _scrollController.animateTo(
            maxScroll,
            duration: SDMotion.fast,
            curve: SDMotion.curve,
          );
        }
      });
    }
  }

  @override
  void dispose() {
    _scrollController.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final colors = context.sdColors;
    final hasPartialUser = widget.partialUserTranscript.trim().isNotEmpty;
    final hasPartialAssistant =
        widget.partialAssistantTranscript.trim().isNotEmpty;
    final totalItems = widget.transcripts.length +
        (hasPartialUser ? 1 : 0) +
        (hasPartialAssistant ? 1 : 0);

    if (totalItems == 0) {
      return Center(
        child: Padding(
          padding: const EdgeInsets.symmetric(horizontal: SDSpacing.xl),
          child: Text(
            'Parlez naturellement, la transcription en direct apparaîtra ici.',
            textAlign: TextAlign.center,
            style: TextStyle(
              color: colors.textMuted,
              fontSize: 13.5,
              height: 1.45,
            ),
          ),
        ),
      );
    }

    return ListView.separated(
      controller: _scrollController,
      padding: const EdgeInsets.symmetric(
        horizontal: SDSpacing.lg,
        vertical: SDSpacing.sm,
      ),
      itemCount: totalItems,
      separatorBuilder: (_, _) => const SizedBox(height: SDSpacing.sm),
      itemBuilder: (context, index) {
        if (index < widget.transcripts.length) {
          final item = widget.transcripts[index];
          return _TranscriptBubble(
            role: item.role,
            text: item.text,
            isPartial: !item.isFinal,
          );
        }

        final partialIdx = index - widget.transcripts.length;
        if (hasPartialUser && partialIdx == 0) {
          return _TranscriptBubble(
            role: 'user',
            text: widget.partialUserTranscript,
            isPartial: true,
          );
        }

        return _TranscriptBubble(
          role: 'assistant',
          text: widget.partialAssistantTranscript,
          isPartial: true,
        );
      },
    );
  }
}

class _TranscriptBubble extends StatelessWidget {
  const _TranscriptBubble({
    required this.role,
    required this.text,
    required this.isPartial,
  });

  final String role;
  final String text;
  final bool isPartial;

  @override
  Widget build(BuildContext context) {
    final colors = context.sdColors;
    final isUser = role == 'user';

    return Align(
      alignment: isUser ? Alignment.centerRight : Alignment.centerLeft,
      child: ConstrainedBox(
        constraints: const BoxConstraints(maxWidth: 520),
        child: Container(
          padding: const EdgeInsets.symmetric(
            horizontal: SDSpacing.md + 2,
            vertical: SDSpacing.sm + 2,
          ),
          decoration: BoxDecoration(
            color: isUser
                ? colors.userBubble
                : colors.surface.withValues(alpha: 0.85),
            borderRadius: BorderRadius.circular(SDRadius.lg),
            border: Border.all(
              color: isPartial
                  ? colors.accent.withValues(alpha: 0.55)
                  : (isUser ? colors.userBubbleBorder : colors.border),
              width: isPartial ? 1.1 : 0.8,
            ),
          ),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            mainAxisSize: MainAxisSize.min,
            children: [
              Text(
                isUser
                    ? (isPartial ? 'Vous (en cours…)' : 'Vous')
                    : (isPartial ? 'SD CHAT AI (en cours…)' : 'SD CHAT AI'),
                style: TextStyle(
                  color: isPartial ? colors.accent : colors.textMuted,
                  fontSize: 11,
                  fontWeight: FontWeight.w600,
                  letterSpacing: 0.2,
                ),
              ),
              const SizedBox(height: 3),
              Text(
                text,
                style: TextStyle(
                  color: colors.textPrimary,
                  fontSize: 14,
                  height: 1.4,
                  fontStyle: isPartial ? FontStyle.italic : FontStyle.normal,
                ),
              ),
            ],
          ),
        ),
      ),
    );
  }
}
