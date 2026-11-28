import 'package:flutter/material.dart';
import 'package:image_picker/image_picker.dart';
import '../../../core/i18n/settings_strings.dart';
import '../../../core/services/auth_service.dart';
import '../../../core/services/settings_service.dart';
import '../../../core/theme/sd_chat_palette_extension.dart';
import '../../../core/theme/sd_chat_tokens.dart';
import '../../../shared/widgets/sd_button.dart';
import '../../../shared/widgets/sd_card.dart';
import '../../../shared/widgets/sd_text_field.dart';
import '../services/support_service.dart';

class HelpFeedbackScreen extends StatefulWidget {
  const HelpFeedbackScreen({super.key});

  @override
  State<HelpFeedbackScreen> createState() => _HelpFeedbackScreenState();
}

class _HelpFeedbackScreenState extends State<HelpFeedbackScreen> {
  final _supportService = SupportService.instance;
  final _subjectController = TextEditingController();
  final _descriptionController = TextEditingController();
  final _emailController = TextEditingController();

  String _selectedCategory = 'bug';
  XFile? _attachedScreenshot;
  bool _isSubmitting = false;
  late Map<String, dynamic> _diagnostics;

  @override
  void initState() {
    super.initState();
    _emailController.text = AuthService().currentUserEmail ?? '';
    _diagnostics = _supportService.getDeviceDiagnostics();
  }

  @override
  void dispose() {
    _subjectController.dispose();
    _descriptionController.dispose();
    _emailController.dispose();
    super.dispose();
  }

  Future<void> _pickScreenshot() async {
    final picker = ImagePicker();
    final picked = await picker.pickImage(
      source: ImageSource.gallery,
      maxWidth: 1200,
      imageQuality: 80,
    );
    if (picked != null && mounted) {
      setState(() {
        _attachedScreenshot = picked;
      });
    }
  }

  Future<void> _submit() async {
    final colors = context.sdColors;
    final lang = SettingsService.instance.languageCode;
    final subject = _subjectController.text.trim();
    final description = _descriptionController.text.trim();

    if (subject.isEmpty || description.isEmpty) {
      ScaffoldMessenger.of(context).showSnackBar(
        SnackBar(
          content: Text(SettingsStrings.t('feedback_error_fill', lang)),
          backgroundColor: colors.error,
        ),
      );
      return;
    }

    setState(() => _isSubmitting = true);

    final success = await _supportService.submitFeedback(
      category: _selectedCategory,
      subject: subject,
      description: description,
      email: _emailController.text.trim(),
      deviceInfo: _diagnostics,
    );

    if (mounted) {
      setState(() => _isSubmitting = false);
      if (success) {
        ScaffoldMessenger.of(context).showSnackBar(
          SnackBar(
            content: Text(SettingsStrings.t('feedback_success', lang)),
            backgroundColor: colors.success,
          ),
        );
        Navigator.pop(context);
      } else {
        ScaffoldMessenger.of(context).showSnackBar(
          SnackBar(
            content: const Text('Échec de l\'envoi du rapport. Veuillez réessayer.'),
            backgroundColor: colors.error,
          ),
        );
      }
    }
  }

  @override
  Widget build(BuildContext context) {
    final colors = context.sdColors;
    final lang = SettingsService.instance.languageCode;

    final categories = [
      {
        'key': 'bug',
        'label': SettingsStrings.t('feedback_type_bug', lang),
        'icon': Icons.bug_report_rounded,
      },
      {
        'key': 'suggestion',
        'label': SettingsStrings.t('feedback_type_suggestion', lang),
        'icon': Icons.lightbulb_rounded,
      },
      {
        'key': 'billing',
        'label': SettingsStrings.t('feedback_type_billing', lang),
        'icon': Icons.credit_card_rounded,
      },
      {
        'key': 'other',
        'label': SettingsStrings.t('feedback_type_other', lang),
        'icon': Icons.help_outline_rounded,
      },
    ];

    return Scaffold(
      backgroundColor: colors.background,
      appBar: AppBar(
        backgroundColor: colors.surface,
        elevation: 0,
        title: Text(
          SettingsStrings.t('help_title', lang),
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
          child: SingleChildScrollView(
            padding: const EdgeInsets.all(SDSpacing.xl),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(
                  SettingsStrings.t('feedback_type', lang),
                  style: TextStyle(
                    fontSize: 13,
                    fontWeight: FontWeight.w600,
                    color: colors.textSecondary,
                  ),
                ),
                const SizedBox(height: SDSpacing.sm),
                Container(
                  padding: const EdgeInsets.symmetric(horizontal: SDSpacing.md + 2),
                  decoration: BoxDecoration(
                    color: colors.surface,
                    borderRadius: BorderRadius.circular(SDRadius.md),
                    border: Border.all(color: colors.borderMedium, width: 0.8),
                  ),
                  child: DropdownButtonHideUnderline(
                    child: DropdownButton<String>(
                      value: _selectedCategory,
                      dropdownColor: colors.surfaceSecondary,
                      icon: Icon(Icons.arrow_drop_down, color: colors.accent),
                      isExpanded: true,
                      items: categories.map((cat) {
                        return DropdownMenuItem<String>(
                          value: cat['key'] as String,
                          child: Row(
                            children: [
                              Icon(cat['icon'] as IconData, size: 18, color: colors.accent),
                              const SizedBox(width: SDSpacing.sm + 2),
                              Text(
                                cat['label'] as String,
                                style: TextStyle(color: colors.textPrimary, fontSize: 14),
                              ),
                            ],
                          ),
                        );
                      }).toList(),
                      onChanged: (val) {
                        if (val != null) setState(() => _selectedCategory = val);
                      },
                    ),
                  ),
                ),
                const SizedBox(height: SDSpacing.lg + 2),

                SDTextField(
                  controller: _subjectController,
                  label: SettingsStrings.t('feedback_subject', lang),
                  hintText: 'Ex: Problème de rendu de formule mathématique',
                  enabled: !_isSubmitting,
                ),
                const SizedBox(height: SDSpacing.lg + 2),

                SDTextField(
                  controller: _descriptionController,
                  label: SettingsStrings.t('feedback_desc', lang),
                  hintText:
                      'Décrivez précisément la situation rencontrée ou votre suggestion...',
                  maxLines: 5,
                  minLines: 4,
                  enabled: !_isSubmitting,
                ),
                const SizedBox(height: SDSpacing.lg + 2),

                // Capture d'écran
                SDCard(
                  padding: const EdgeInsets.all(SDSpacing.md + 2),
                  borderRadius: SDRadius.md,
                  child: Row(
                    children: [
                      Icon(Icons.image_outlined, color: colors.accent, size: 22),
                      const SizedBox(width: SDSpacing.md),
                      Expanded(
                        child: Column(
                          crossAxisAlignment: CrossAxisAlignment.start,
                          children: [
                            Text(
                              SettingsStrings.t('feedback_attach_image', lang),
                              style: TextStyle(
                                color: colors.textPrimary,
                                fontSize: 13,
                                fontWeight: FontWeight.w600,
                              ),
                            ),
                            Text(
                              _attachedScreenshot != null
                                  ? _attachedScreenshot!.name
                                  : 'Facultatif',
                              style: TextStyle(
                                color: _attachedScreenshot != null
                                    ? colors.success
                                    : colors.textMuted,
                                fontSize: 12,
                              ),
                              maxLines: 1,
                              overflow: TextOverflow.ellipsis,
                            ),
                          ],
                        ),
                      ),
                      const SizedBox(width: SDSpacing.sm),
                      SDButton(
                        label: _attachedScreenshot != null ? 'Modifier' : 'Ajouter',
                        variant: SDButtonVariant.secondary,
                        size: SDButtonSize.sm,
                        onPressed: _isSubmitting ? null : _pickScreenshot,
                      ),
                    ],
                  ),
                ),
                const SizedBox(height: SDSpacing.xl),

                // Diagnostic système automatique
                SDCard(
                  variant: SDCardVariant.elevated,
                  padding: const EdgeInsets.all(SDSpacing.md + 2),
                  borderRadius: SDRadius.md,
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Row(
                        children: [
                          Icon(Icons.info_outline_rounded, size: 16, color: colors.accent),
                          const SizedBox(width: SDSpacing.sm),
                          Text(
                            SettingsStrings.t('feedback_diag_title', lang),
                            style: TextStyle(
                              fontSize: 12,
                              fontWeight: FontWeight.w600,
                              color: colors.textPrimary,
                            ),
                          ),
                        ],
                      ),
                      const SizedBox(height: 6),
                      Text(
                        SettingsStrings.t('feedback_diag_info', lang),
                        style: TextStyle(fontSize: 11, color: colors.textMuted),
                      ),
                      const SizedBox(height: 6),
                      Text(
                        'OS: ${_diagnostics['platform']} • Ver: ${_diagnostics['app_version']} • Dest: sd.ai.founder@gmail.com',
                        style: TextStyle(
                          fontSize: 11,
                          color: colors.textSecondary,
                          fontFamily: 'monospace',
                        ),
                      ),
                    ],
                  ),
                ),
                const SizedBox(height: SDSpacing.xxl),

                // Bouton Envoyer
                SDButton(
                  label: _isSubmitting
                      ? 'Envoi en cours...'
                      : SettingsStrings.t('feedback_send_btn', lang),
                  icon: Icons.send_rounded,
                  size: SDButtonSize.lg,
                  fullWidth: true,
                  isLoading: _isSubmitting,
                  onPressed: _isSubmitting ? null : _submit,
                ),
              ],
            ),
          ),
        ),
      ),
    );
  }
}
