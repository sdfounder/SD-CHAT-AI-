import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_markdown/flutter_markdown.dart';
import 'package:markdown/markdown.dart' as md;
import '../../../core/theme/sd_chat_palette_extension.dart';
import '../../../core/theme/sd_chat_tokens.dart';
import '../../../core/config/app_config.dart';
import '../../../core/services/sync_service.dart';
import '../../../core/services/settings_service.dart';
import '../../../shared/models/chat_message.dart';
import 'attachment_view.dart';
import '../../../shared/widgets/sd_chat_logo_widget.dart';

class MessageBubble extends StatefulWidget {
  final ChatMessage message;
  final String? contentOverride;
  final void Function(ChatMessage message)? onEdit;

  const MessageBubble({
    super.key,
    required this.message,
    this.contentOverride,
    this.onEdit,
  });

  @override
  State<MessageBubble> createState() => _MessageBubbleState();
}

class _MessageBubbleState extends State<MessageBubble> {
  bool _copied = false;

  void _copyToClipboard(String text, {String label = 'Message copié'}) {
    final colors = context.sdColors;
    HapticFeedback.lightImpact();
    Clipboard.setData(ClipboardData(text: text));
    setState(() => _copied = true);

    ScaffoldMessenger.of(context).hideCurrentSnackBar();
    ScaffoldMessenger.of(context).showSnackBar(
      SnackBar(
        content: Row(
          children: [
            Icon(Icons.check_circle_rounded, color: colors.success, size: 16),
            const SizedBox(width: SDSpacing.sm),
            Text(label),
          ],
        ),
        duration: const Duration(seconds: 2),
      ),
    );

    Future.delayed(const Duration(seconds: 2), () {
      if (mounted) setState(() => _copied = false);
    });
  }

  String _formatModelName() {
    final raw = SyncService.instance.activeModelName ?? AppConfig.defaultModel;
    if (raw.contains('3.8')) return 'Gemini 3.8 Flash';
    if (raw.contains('3.6')) return 'Gemini 3.6 Flash';
    if (raw.contains('2.5')) return 'Gemini 2.5 Flash';
    if (raw.contains('flash-latest')) return 'Gemini Flash';
    return raw.replaceAll('models/', '');
  }

  @override
  Widget build(BuildContext context) {
    final content = widget.message.isUser
        ? _buildUserBubble(context)
        : _buildAssistantMessage(context);

    // Ne pas relancer l'animation d'entrée pendant le streaming actif ou si animations désactivées
    if (widget.message.isStreaming || context.sdReduceMotion) {
      return content;
    }

    return TweenAnimationBuilder<double>(
      tween: Tween<double>(begin: 0.0, end: 1.0),
      duration: SDMotion.normal,
      curve: SDMotion.curve,
      builder: (context, value, child) {
        return Opacity(
          opacity: value,
          child: Transform.translate(
            offset: Offset(0, (1.0 - value) * 5),
            child: child,
          ),
        );
      },
      child: content,
    );
  }

  Widget _buildUserBubble(BuildContext context) {
    final colors = context.sdColors;
    final effectiveContent = widget.contentOverride ?? widget.message.content;
    final hasContent = effectiveContent.trim().isNotEmpty;
    final hasAttachments = widget.message.attachments.isNotEmpty;

    return Align(
      alignment: Alignment.centerRight,
      child: Container(
        margin: const EdgeInsets.only(
          top: SDSpacing.sm,
          bottom: SDSpacing.sm,
          left: 44,
          right: SDSpacing.lg,
        ),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.end,
          children: [
            if (hasAttachments)
              MessageAttachmentsView(
                attachments: widget.message.attachments,
                isUser: true,
              ),

            if (hasContent)
              Container(
                padding: const EdgeInsets.symmetric(horizontal: SDSpacing.lg, vertical: SDSpacing.md),
                decoration: BoxDecoration(
                  color: colors.userBubble,
                  borderRadius: const BorderRadius.only(
                    topLeft: Radius.circular(18),
                    topRight: Radius.circular(18),
                    bottomLeft: Radius.circular(18),
                    bottomRight: Radius.circular(5),
                  ),
                  border: Border.all(
                    color: colors.userBubbleBorder,
                    width: 0.8,
                  ),
                ),
                child: SelectableText(
                  effectiveContent,
                  style: TextStyle(
                    color: colors.textPrimary,
                    fontSize: 15 * SettingsService.instance.fontScale,
                    height: 1.48,
                    letterSpacing: -0.1,
                  ),
                ),
              ),
            const SizedBox(height: SDSpacing.xs),

            // Barre d'actions sous le message utilisateur
            Row(
              mainAxisSize: MainAxisSize.min,
              children: [
                if (widget.onEdit != null)
                  Semantics(
                    button: true,
                    label: 'Modifier le message',
                    child: Tooltip(
                      message: 'Modifier',
                      child: InkWell(
                        onTap: () {
                          HapticFeedback.selectionClick();
                          widget.onEdit!(widget.message);
                        },
                        borderRadius: BorderRadius.circular(SDRadius.xs),
                        child: Padding(
                          padding: const EdgeInsets.symmetric(horizontal: SDSpacing.sm, vertical: SDSpacing.xs),
                          child: Row(
                            mainAxisSize: MainAxisSize.min,
                            children: [
                              Icon(Icons.edit_outlined, size: 14, color: colors.textMuted),
                              const SizedBox(width: SDSpacing.xs),
                              Text(
                                'Modifier',
                                style: TextStyle(
                                  fontSize: 11.5,
                                  color: colors.textMuted,
                                  fontWeight: FontWeight.w500,
                                ),
                              ),
                            ],
                          ),
                        ),
                      ),
                    ),
                  ),
                const SizedBox(width: SDSpacing.xs),
                Semantics(
                  button: true,
                  label: 'Copier le message',
                  child: Tooltip(
                    message: 'Copier',
                    child: InkWell(
                      onTap: () => _copyToClipboard(effectiveContent, label: 'Message copié'),
                      borderRadius: BorderRadius.circular(SDRadius.xs),
                      child: Padding(
                        padding: const EdgeInsets.symmetric(horizontal: SDSpacing.sm, vertical: SDSpacing.xs),
                        child: Row(
                          mainAxisSize: MainAxisSize.min,
                          children: [
                            Icon(
                              _copied ? Icons.check_rounded : Icons.copy_outlined,
                              size: 14,
                              color: _copied ? colors.success : colors.textMuted,
                            ),
                            const SizedBox(width: SDSpacing.xs),
                            Text(
                              _copied ? 'Copié' : 'Copier',
                              style: TextStyle(
                                fontSize: 11.5,
                                color: _copied ? colors.success : colors.textMuted,
                                fontWeight: FontWeight.w500,
                              ),
                            ),
                          ],
                        ),
                      ),
                    ),
                  ),
                ),
              ],
            ),
          ],
        ),
      ),
    );
  }

  Widget _buildAssistantMessage(BuildContext context) {
    final colors = context.sdColors;
    final isStreaming = widget.message.isStreaming;
    final effectiveContent = widget.contentOverride ?? widget.message.content;

    return Container(
      margin: const EdgeInsets.symmetric(vertical: SDSpacing.md - 2, horizontal: SDSpacing.lg),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          // En-tête assistant avec badge d'intelligence et modèle
          Row(
            children: [
              Container(
                padding: const EdgeInsets.all(5),
                decoration: BoxDecoration(
                  color: colors.surfaceHighlight,
                  shape: BoxShape.circle,
                  border: Border.all(
                    color: colors.accent.withValues(alpha: 0.4),
                    width: 1,
                  ),
                ),
                child: const SDChatLogo(
                  size: 15,
                  withGlow: false,
                ),
              ),
              const SizedBox(width: SDSpacing.md - 2),
              Text(
                'SD CHAT AI',
                style: TextStyle(
                  color: colors.accent,
                  fontWeight: FontWeight.w700,
                  fontSize: 13,
                  letterSpacing: 0.4,
                ),
              ),
              const SizedBox(width: SDSpacing.sm),
              Container(
                padding: const EdgeInsets.symmetric(horizontal: 6, vertical: 2),
                decoration: BoxDecoration(
                  color: colors.surfaceSecondary,
                  borderRadius: BorderRadius.circular(SDRadius.xs),
                  border: Border.all(color: colors.border, width: 0.6),
                ),
                child: Text(
                  _formatModelName(),
                  style: TextStyle(
                    fontSize: 10.5,
                    fontWeight: FontWeight.w500,
                    color: colors.textMuted,
                  ),
                ),
              ),
              if (isStreaming) ...[
                const SizedBox(width: SDSpacing.sm),
                SizedBox(
                  width: 10,
                  height: 10,
                  child: CircularProgressIndicator(
                    strokeWidth: 1.6,
                    color: colors.accent,
                  ),
                ),
              ],
            ],
          ),
          const SizedBox(height: SDSpacing.md - 2),

          // Contenu du message rendu en Markdown riche
          Padding(
            padding: const EdgeInsets.only(left: SDSpacing.xs),
            child: _buildMarkdownContent(context, effectiveContent, isStreaming),
          ),

          // Barre d'actions sous la réponse finalisée
          if (!isStreaming && effectiveContent.isNotEmpty) ...[
            const SizedBox(height: SDSpacing.sm),
            Padding(
              padding: const EdgeInsets.only(left: SDSpacing.xs),
              child: Row(
                children: [
                  Semantics(
                    button: true,
                    label: 'Copier la réponse',
                    child: Tooltip(
                      message: 'Copier la réponse',
                      child: InkWell(
                        onTap: () => _copyToClipboard(effectiveContent, label: 'Réponse copiée'),
                        borderRadius: BorderRadius.circular(SDRadius.sm),
                        child: Container(
                          padding: const EdgeInsets.symmetric(horizontal: SDSpacing.md - 2, vertical: 5),
                          decoration: BoxDecoration(
                            color: colors.surfaceSecondary,
                            borderRadius: BorderRadius.circular(SDRadius.sm),
                            border: Border.all(color: colors.border, width: 0.8),
                          ),
                          child: Row(
                            mainAxisSize: MainAxisSize.min,
                            children: [
                              Icon(
                                _copied ? Icons.check_rounded : Icons.copy_rounded,
                                size: 13,
                                color: _copied ? colors.success : colors.textSecondary,
                              ),
                              const SizedBox(width: 5),
                              Text(
                                _copied ? 'Copié' : 'Copier',
                                style: TextStyle(
                                  fontSize: 11.5,
                                  fontWeight: FontWeight.w500,
                                  color: _copied ? colors.success : colors.textSecondary,
                                ),
                              ),
                            ],
                          ),
                        ),
                      ),
                    ),
                  ),
                ],
              ),
            ),
          ],
        ],
      ),
    );
  }

  Widget _buildMarkdownContent(BuildContext context, String content, bool isStreaming) {
    if (content.isEmpty) {
      return const SizedBox.shrink();
    }

    final colors = context.sdColors;
    final scale = SettingsService.instance.fontScale;
    final theme = Theme.of(context);
    final markdownStyle = MarkdownStyleSheet.fromTheme(theme).copyWith(
      p: TextStyle(
        color: colors.textPrimary,
        fontSize: 15.5 * scale,
        height: 1.58,
        letterSpacing: -0.1,
      ),
      h1: TextStyle(
        color: colors.textPrimary,
        fontSize: 21 * scale,
        fontWeight: FontWeight.w700,
        height: 1.35,
        letterSpacing: -0.4,
      ),
      h2: TextStyle(
        color: colors.textPrimary,
        fontSize: 18.5 * scale,
        fontWeight: FontWeight.w600,
        height: 1.35,
        letterSpacing: -0.3,
      ),
      h3: TextStyle(
        color: colors.textPrimary,
        fontSize: 16.5 * scale,
        fontWeight: FontWeight.w600,
        height: 1.35,
      ),
      code: TextStyle(
        backgroundColor: colors.surfaceHighlight,
        color: colors.accent,
        fontFamily: 'monospace',
        fontSize: 13.5 * scale,
      ),
      blockquote: TextStyle(
        color: colors.textSecondary,
        fontStyle: FontStyle.italic,
        fontSize: 14 * scale,
        height: 1.45,
      ),
      blockquoteDecoration: BoxDecoration(
        color: colors.surfaceHighlight.withValues(alpha: 0.35),
        borderRadius: const BorderRadius.only(
          topRight: Radius.circular(8),
          bottomRight: Radius.circular(8),
        ),
        border: Border(
          left: BorderSide(color: colors.accent, width: 3),
        ),
      ),
      listBullet: TextStyle(
        color: colors.accent,
        fontSize: 15 * scale,
        fontWeight: FontWeight.bold,
      ),
      tableBorder: TableBorder.all(
        color: colors.borderMedium,
        width: 0.8,
      ),
      tableHead: TextStyle(
        color: colors.accent,
        fontWeight: FontWeight.w600,
        fontSize: 13.5 * scale,
      ),
      tableBody: TextStyle(
        color: colors.textPrimary,
        fontSize: 13.5 * scale,
      ),
    );

    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        SelectionArea(
          child: MarkdownBody(
            data: content,
            styleSheet: markdownStyle,
            builders: {
              'code': _CodeElementBuilder(context),
            },
          ),
        ),
        if (isStreaming)
          const Padding(
            padding: EdgeInsets.only(top: SDSpacing.xs),
            child: _StreamingPulseCursor(),
          ),
      ],
    );
  }
}

class _StreamingPulseCursor extends StatefulWidget {
  const _StreamingPulseCursor();

  @override
  State<_StreamingPulseCursor> createState() => _StreamingPulseCursorState();
}

class _StreamingPulseCursorState extends State<_StreamingPulseCursor>
    with SingleTickerProviderStateMixin {
  late AnimationController _anim;

  @override
  void initState() {
    super.initState();
    _anim = AnimationController(
      vsync: this,
      duration: const Duration(milliseconds: 650),
    )..repeat(reverse: true);
  }

  @override
  void dispose() {
    _anim.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final colors = context.sdColors;
    final reduceMotion = context.sdReduceMotion;

    return AnimatedBuilder(
      animation: _anim,
      builder: (context, child) {
        return Opacity(
          opacity: reduceMotion ? 0.9 : 0.2 + 0.8 * _anim.value,
          child: Container(
            width: 8,
            height: 15,
            decoration: BoxDecoration(
              color: colors.accent,
              borderRadius: BorderRadius.circular(2),
            ),
          ),
        );
      },
    );
  }
}

class _CodeElementBuilder extends MarkdownElementBuilder {
  final BuildContext context;
  _CodeElementBuilder(this.context);

  @override
  Widget? visitElementAfterWithContext(
    BuildContext context,
    md.Element element,
    TextStyle? preferredStyle,
    TextStyle? parentStyle,
  ) {
    final rawText = element.textContent;
    final className = element.attributes['class'] ?? '';
    final isFencedBlock = rawText.contains('\n') || className.startsWith('language-');
    if (!isFencedBlock) {
      return null;
    }

    String language = 'code';
    if (className.startsWith('language-')) {
      language = className.substring('language-'.length);
    }

    return _CodeBlockCard(code: rawText.trim(), language: language);
  }
}

class _CodeBlockCard extends StatefulWidget {
  final String code;
  final String language;

  const _CodeBlockCard({required this.code, required this.language});

  @override
  State<_CodeBlockCard> createState() => _CodeBlockCardState();
}

class _CodeBlockCardState extends State<_CodeBlockCard> {
  bool _copied = false;

  void _copy() {
    final colors = context.sdColors;
    HapticFeedback.lightImpact();
    Clipboard.setData(ClipboardData(text: widget.code));
    setState(() => _copied = true);

    ScaffoldMessenger.of(context).hideCurrentSnackBar();
    ScaffoldMessenger.of(context).showSnackBar(
      SnackBar(
        content: Row(
          children: [
            Icon(Icons.check_circle_rounded, color: colors.success, size: 16),
            const SizedBox(width: SDSpacing.sm),
            const Text('Code copié dans le presse-papier'),
          ],
        ),
        duration: const Duration(seconds: 2),
      ),
    );

    Future.delayed(const Duration(seconds: 2), () {
      if (mounted) setState(() => _copied = false);
    });
  }

  @override
  Widget build(BuildContext context) {
    final colors = context.sdColors;

    return Container(
      margin: const EdgeInsets.symmetric(vertical: SDSpacing.sm),
      decoration: BoxDecoration(
        color: colors.codeBackground,
        borderRadius: BorderRadius.circular(SDRadius.md),
        border: Border.all(color: colors.codeBorder, width: 1),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          // En-tête du bloc de code
          Container(
            padding: const EdgeInsets.symmetric(horizontal: SDSpacing.md + 2, vertical: 7),
            decoration: BoxDecoration(
              color: colors.surfaceHighlight,
              borderRadius: const BorderRadius.vertical(top: Radius.circular(11)),
            ),
            child: Row(
              mainAxisAlignment: MainAxisAlignment.spaceBetween,
              children: [
                Row(
                  children: [
                    Container(
                      width: 8,
                      height: 8,
                      decoration: BoxDecoration(
                        color: colors.accent,
                        shape: BoxShape.circle,
                      ),
                    ),
                    const SizedBox(width: SDSpacing.sm),
                    Text(
                      widget.language.toUpperCase(),
                      style: TextStyle(
                        color: colors.textSecondary,
                        fontSize: 11.5,
                        fontFamily: 'monospace',
                        fontWeight: FontWeight.w700,
                        letterSpacing: 0.5,
                      ),
                    ),
                  ],
                ),
                Semantics(
                  button: true,
                  label: 'Copier le code',
                  child: Tooltip(
                    message: 'Copier le code',
                    child: InkWell(
                      onTap: _copy,
                      borderRadius: BorderRadius.circular(SDRadius.xs),
                      child: Padding(
                        padding: const EdgeInsets.symmetric(horizontal: SDSpacing.sm, vertical: 3),
                        child: AnimatedSwitcher(
                          duration: context.sdReduceMotion ? Duration.zero : SDMotion.fast,
                          child: Row(
                            key: ValueKey<bool>(_copied),
                            mainAxisSize: MainAxisSize.min,
                            children: [
                              Icon(
                                _copied ? Icons.check_rounded : Icons.copy_rounded,
                                size: 13,
                                color: _copied ? colors.success : colors.accent,
                              ),
                              const SizedBox(width: 5),
                              Text(
                                _copied ? 'Copié !' : 'Copier',
                                style: TextStyle(
                                  color: _copied ? colors.success : colors.accent,
                                  fontSize: 11.5,
                                  fontWeight: FontWeight.w600,
                                ),
                              ),
                            ],
                          ),
                        ),
                      ),
                    ),
                  ),
                ),
              ],
            ),
          ),
          // Corps de code avec défilement horizontal fluide
          Padding(
            padding: const EdgeInsets.all(SDSpacing.md + 2),
            child: SingleChildScrollView(
              scrollDirection: Axis.horizontal,
              child: SelectableText(
                widget.code,
                style: TextStyle(
                  fontFamily: 'monospace',
                  fontSize: 13.5,
                  color: colors.textPrimary,
                  height: 1.48,
                ),
              ),
            ),
          ),
        ],
      ),
    );
  }
}
