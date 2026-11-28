import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:url_launcher/url_launcher.dart';
import '../../../core/i18n/settings_strings.dart';
import '../../../core/services/settings_service.dart';
import '../../../core/theme/sd_chat_palette_extension.dart';
import '../../../core/theme/sd_chat_tokens.dart';
import '../../../shared/widgets/sd_button.dart';
import '../../../shared/widgets/sd_card.dart';
import '../services/share_service.dart';

class SharedLinksScreen extends StatefulWidget {
  const SharedLinksScreen({super.key});

  @override
  State<SharedLinksScreen> createState() => _SharedLinksScreenState();
}

class _SharedLinksScreenState extends State<SharedLinksScreen> {
  final _shareService = ShareService.instance;
  bool _isLoading = true;
  List<SharedLinkItem> _links = [];

  @override
  void initState() {
    super.initState();
    _loadLinks();
  }

  Future<void> _loadLinks() async {
    final list = await _shareService.fetchSharedLinks();
    if (mounted) {
      setState(() {
        _links = list;
        _isLoading = false;
      });
    }
  }

  Future<void> _revoke(SharedLinkItem item) async {
    final colors = context.sdColors;
    final lang = SettingsService.instance.languageCode;
    final confirmed = await showDialog<bool>(
      context: context,
      builder: (ctx) => AlertDialog(
        backgroundColor: colors.surface,
        shape: RoundedRectangleBorder(
          borderRadius: BorderRadius.circular(SDRadius.lg + 2),
          side: BorderSide(color: colors.borderMedium, width: 0.8),
        ),
        title: Text(
          SettingsStrings.t('revoke', lang),
          style: TextStyle(color: colors.textPrimary, fontWeight: FontWeight.w700),
        ),
        content: Text(
          'Voulez-vous vraiment désactiver ce lien public ? Toute personne essayant d\'y accéder recevra un message d\'expiration.',
          style: TextStyle(color: colors.textSecondary, height: 1.4),
        ),
        actions: [
          SDButton(
            label: SettingsStrings.t('cancel', lang),
            variant: SDButtonVariant.ghost,
            size: SDButtonSize.sm,
            onPressed: () => Navigator.pop(ctx, false),
          ),
          SDButton(
            label: SettingsStrings.t('revoke', lang),
            variant: SDButtonVariant.danger,
            size: SDButtonSize.sm,
            onPressed: () => Navigator.pop(ctx, true),
          ),
        ],
      ),
    );

    if (confirmed == true) {
      final success = await _shareService.revokeSharedLink(item.id);
      if (success && mounted) {
        ScaffoldMessenger.of(context).showSnackBar(
          SnackBar(
            content: Text(SettingsStrings.t('link_revoked_success', lang)),
            backgroundColor: colors.success,
          ),
        );
        _loadLinks();
      }
    }
  }

  void _copyLink(String url) {
    final colors = context.sdColors;
    final lang = SettingsService.instance.languageCode;
    Clipboard.setData(ClipboardData(text: url));
    ScaffoldMessenger.of(context).showSnackBar(
      SnackBar(
        content: Text(SettingsStrings.t('link_copied', lang)),
        backgroundColor: colors.success,
        duration: const Duration(seconds: 2),
      ),
    );
  }

  Future<void> _openLink(String url) async {
    try {
      final uri = Uri.parse(url);
      if (await canLaunchUrl(uri)) {
        await launchUrl(uri, mode: LaunchMode.externalApplication);
      }
    } catch (e) {
      debugPrint('Cannot launch link: $e');
    }
  }

  @override
  Widget build(BuildContext context) {
    final colors = context.sdColors;
    final lang = SettingsService.instance.languageCode;

    return Scaffold(
      backgroundColor: colors.background,
      appBar: AppBar(
        backgroundColor: colors.surface,
        elevation: 0,
        title: Text(
          SettingsStrings.t('shared_links', lang),
          style: TextStyle(
            fontSize: 18,
            fontWeight: FontWeight.w700,
            color: colors.textPrimary,
          ),
        ),
      ),
      body: Center(
        child: ConstrainedBox(
          constraints: const BoxConstraints(maxWidth: SDBreakpoints.contentMaxWidth),
          child: _isLoading
              ? Center(child: CircularProgressIndicator(color: colors.accent))
              : _links.isEmpty
                  ? Center(
                      child: Padding(
                        padding: const EdgeInsets.all(SDSpacing.xxl),
                        child: Column(
                          mainAxisSize: MainAxisSize.min,
                          children: [
                            Container(
                              padding: const EdgeInsets.all(SDSpacing.lg),
                              decoration: BoxDecoration(
                                color: colors.surfaceSecondary,
                                shape: BoxShape.circle,
                              ),
                              child: Icon(
                                Icons.share_outlined,
                                size: 40,
                                color: colors.textMuted,
                              ),
                            ),
                            const SizedBox(height: SDSpacing.lg),
                            Text(
                              SettingsStrings.t('no_shared_links', lang),
                              style: TextStyle(
                                color: colors.textPrimary,
                                fontSize: 16,
                                fontWeight: FontWeight.w600,
                              ),
                            ),
                            const SizedBox(height: SDSpacing.sm),
                            Text(
                              SettingsStrings.t('no_shared_links_desc', lang),
                              textAlign: TextAlign.center,
                              style: TextStyle(
                                color: colors.textSecondary,
                                fontSize: 13,
                              ),
                            ),
                          ],
                        ),
                      ),
                    )
                  : ListView.separated(
                      padding: const EdgeInsets.all(SDSpacing.lg),
                      itemCount: _links.length,
                      separatorBuilder: (context, index) =>
                          const SizedBox(height: SDSpacing.md),
                      itemBuilder: (context, index) {
                        final item = _links[index];
                        final badgeColor = item.isRevoked ? colors.error : colors.success;

                        return SDCard(
                          padding: const EdgeInsets.all(SDSpacing.lg),
                          borderRadius: SDRadius.md,
                          child: Column(
                            crossAxisAlignment: CrossAxisAlignment.start,
                            children: [
                              Row(
                                children: [
                                  Expanded(
                                    child: Text(
                                      item.title,
                                      style: TextStyle(
                                        fontSize: 15,
                                        fontWeight: FontWeight.w600,
                                        color: item.isRevoked
                                            ? colors.textMuted
                                            : colors.textPrimary,
                                        decoration: item.isRevoked
                                            ? TextDecoration.lineThrough
                                            : null,
                                      ),
                                      maxLines: 1,
                                      overflow: TextOverflow.ellipsis,
                                    ),
                                  ),
                                  const SizedBox(width: SDSpacing.sm),
                                  Container(
                                    padding: const EdgeInsets.symmetric(
                                      horizontal: SDSpacing.sm,
                                      vertical: 3,
                                    ),
                                    decoration: BoxDecoration(
                                      color: badgeColor.withValues(alpha: 0.12),
                                      borderRadius: BorderRadius.circular(6),
                                    ),
                                    child: Text(
                                      item.isRevoked ? 'Révoqué' : 'Actif',
                                      style: TextStyle(
                                        fontSize: 11,
                                        fontWeight: FontWeight.w600,
                                        color: badgeColor,
                                      ),
                                    ),
                                  ),
                                ],
                              ),
                              const SizedBox(height: SDSpacing.sm),
                              Row(
                                children: [
                                  Icon(
                                    Icons.remove_red_eye_outlined,
                                    size: 14,
                                    color: colors.textMuted,
                                  ),
                                  const SizedBox(width: 4),
                                  Text(
                                    '${item.viewsCount} vue${item.viewsCount > 1 ? 's' : ''}',
                                    style: TextStyle(fontSize: 12, color: colors.textMuted),
                                  ),
                                  const SizedBox(width: SDSpacing.md),
                                  Icon(
                                    Icons.link_rounded,
                                    size: 14,
                                    color: colors.textMuted,
                                  ),
                                  const SizedBox(width: 4),
                                  Expanded(
                                    child: Text(
                                      item.publicUrl,
                                      style: TextStyle(fontSize: 11, color: colors.textMuted),
                                      maxLines: 1,
                                      overflow: TextOverflow.ellipsis,
                                    ),
                                  ),
                                ],
                              ),
                              const SizedBox(height: SDSpacing.md),
                              Wrap(
                                alignment: WrapAlignment.end,
                                spacing: SDSpacing.sm,
                                runSpacing: SDSpacing.xs,
                                children: [
                                  if (!item.isRevoked) ...[
                                    Tooltip(
                                      message: 'Copier le lien',
                                      child: TextButton.icon(
                                        onPressed: () => _copyLink(item.publicUrl),
                                        icon: const Icon(Icons.copy_rounded, size: 14),
                                        label: const Text('Copier',
                                            style: TextStyle(fontSize: 12)),
                                        style: TextButton.styleFrom(
                                            foregroundColor: colors.accent),
                                      ),
                                    ),
                                    Tooltip(
                                      message: 'Ouvrir le lien',
                                      child: TextButton.icon(
                                        onPressed: () => _openLink(item.publicUrl),
                                        icon: const Icon(Icons.open_in_new_rounded, size: 14),
                                        label: const Text('Ouvrir',
                                            style: TextStyle(fontSize: 12)),
                                        style: TextButton.styleFrom(
                                            foregroundColor: colors.textSecondary),
                                      ),
                                    ),
                                    Tooltip(
                                      message: SettingsStrings.t('revoke', lang),
                                      child: TextButton.icon(
                                        onPressed: () => _revoke(item),
                                        icon: const Icon(Icons.link_off_rounded, size: 14),
                                        label: Text(
                                          SettingsStrings.t('revoke', lang),
                                          style: const TextStyle(fontSize: 12),
                                        ),
                                        style: TextButton.styleFrom(
                                            foregroundColor: colors.error),
                                      ),
                                    ),
                                  ] else
                                    Text(
                                      'Accès public révoqué',
                                      style: TextStyle(
                                        color: colors.textMuted,
                                        fontSize: 12,
                                      ),
                                    ),
                                ],
                              ),
                            ],
                          ),
                        );
                      },
                    ),
        ),
      ),
    );
  }
}
