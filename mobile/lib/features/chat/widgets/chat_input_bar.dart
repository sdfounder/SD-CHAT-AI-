import 'dart:io';
import 'dart:ui';
import 'package:flutter/foundation.dart';
import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:image_picker/image_picker.dart';
import 'package:file_picker/file_picker.dart';

import '../../../core/theme/sd_chat_palette_extension.dart';
import '../../../core/theme/sd_chat_tokens.dart';
import '../../../core/services/voice_service.dart';
import '../../../core/services/chat_api_service.dart';
import '../../../shared/models/chat_attachment.dart';
import '../../../shared/widgets/sd_card.dart';
import '../../../shared/widgets/sd_sheet_header.dart';
import '../../live_voice/screens/live_voice_screen.dart';

class ChatInputBar extends StatefulWidget {
  final void Function(String text, List<ChatAttachment> attachments) onSend;
  final bool isStreaming;
  final VoidCallback? onStop;
  final String? conversationId;
  final VoidCallback? onOpenLiveVoice;

  const ChatInputBar({
    super.key,
    required this.onSend,
    this.isStreaming = false,
    this.onStop,
    this.conversationId,
    this.onOpenLiveVoice,
  });

  @override
  State<ChatInputBar> createState() => _ChatInputBarState();
}

class _ChatInputBarState extends State<ChatInputBar> with SingleTickerProviderStateMixin {
  final TextEditingController _controller = TextEditingController();
  final VoiceService _voice = VoiceService();
  final ChatApiService _chatApi = ChatApiService();
  final ImagePicker _imagePicker = ImagePicker();

  late AnimationController _pulseController;
  late Animation<double> _pulseAnimation;

  bool _hasText = false;
  bool _isOpeningLiveVoice = false;
  String _textBeforeDictation = '';

  // Liste des pièces jointes en attente d'envoi
  final List<ChatAttachment> _pendingAttachments = [];

  static const int _maxFileSizeBytes = 10 * 1024 * 1024; // 10 Mo

  @override
  void initState() {
    super.initState();
    _controller.addListener(_onTextChanged);
    _voice.addListener(_onVoiceStateChanged);

    _pulseController = AnimationController(
      vsync: this,
      duration: const Duration(milliseconds: 1000),
    )..repeat(reverse: true);

    _pulseAnimation = Tween<double>(begin: 0.85, end: 1.25).animate(
      CurvedAnimation(parent: _pulseController, curve: Curves.easeInOut),
    );
  }

  void _onTextChanged() {
    final has = _controller.text.trim().isNotEmpty;
    if (has != _hasText) {
      setState(() => _hasText = has);
    }
  }

  void _onVoiceStateChanged() {
    if (!mounted) return;

    setState(() {});

    if (_voice.status == VoiceStatus.permissionDenied) {
      _showFeedbackSnackbar(
        _voice.errorMessage.isNotEmpty
            ? _voice.errorMessage
            : 'Permission microphone refusée. Veuillez l\'autoriser dans les réglages.',
        isError: true,
      );
    } else if (_voice.status == VoiceStatus.unavailable) {
      _showFeedbackSnackbar(
        _voice.errorMessage.isNotEmpty
            ? _voice.errorMessage
            : 'Reconnaissance vocale native indisponible sur cet appareil.',
        isError: true,
      );
    } else if (_voice.status == VoiceStatus.error && _voice.errorMessage.isNotEmpty) {
      _showFeedbackSnackbar(_voice.errorMessage, isError: true);
    }
  }

  void _showFeedbackSnackbar(String message, {bool isError = false}) {
    final colors = context.sdColors;
    ScaffoldMessenger.of(context).hideCurrentSnackBar();
    ScaffoldMessenger.of(context).showSnackBar(
      SnackBar(
        content: Text(
          message,
          style: TextStyle(
            color: isError ? colors.error : colors.textPrimary,
            fontSize: 13,
          ),
        ),
        backgroundColor: colors.surface,
        behavior: SnackBarBehavior.floating,
        shape: RoundedRectangleBorder(
          borderRadius: BorderRadius.circular(SDRadius.md - 2),
          side: BorderSide(
            color: isError ? colors.error.withValues(alpha: 0.5) : colors.borderMedium,
            width: 0.8,
          ),
        ),
        duration: const Duration(seconds: 3),
      ),
    );
  }

  @override
  void dispose() {
    _controller.removeListener(_onTextChanged);
    _voice.removeListener(_onVoiceStateChanged);
    _pulseController.dispose();
    _controller.dispose();
    super.dispose();
  }

  Future<void> _toggleDictation() async {
    if (widget.isStreaming) return;

    if (_voice.isListening) {
      await _voice.stopListening();
    } else {
      _textBeforeDictation = _controller.text.trim();
      await _voice.startListening(
        onResult: (words, isFinal) {
          if (!mounted) return;

          setState(() {
            if (_textBeforeDictation.isNotEmpty) {
              _controller.text = '$_textBeforeDictation $words';
            } else {
              _controller.text = words;
            }
            _controller.selection = TextSelection.fromPosition(
              TextPosition(offset: _controller.text.length),
            );
          });
        },
      );
    }
  }

  /// Ouvre le menu modal pour choisir Image, Photo ou Fichier texte
  void _showAttachmentOptions() {
    if (widget.isStreaming) return;
    HapticFeedback.lightImpact();
    final colors = context.sdColors;

    showModalBottomSheet(
      context: context,
      backgroundColor: colors.surface,
      shape: const RoundedRectangleBorder(
        borderRadius: BorderRadius.vertical(top: Radius.circular(SDRadius.xl)),
      ),
      builder: (ctx) {
        return SafeArea(
          child: Padding(
            padding: const EdgeInsets.fromLTRB(SDSpacing.lg, 0, SDSpacing.lg, SDSpacing.lg),
            child: Column(
              mainAxisSize: MainAxisSize.min,
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                SDSheetHeader(
                  title: 'Ajouter une pièce jointe',
                  subtitle: 'Images, captures ou documents (max 10 Mo)',
                  icon: Icons.attach_file_rounded,
                  onClose: () => Navigator.pop(ctx),
                ),
                const SizedBox(height: SDSpacing.md),
                _buildAttachmentOptionTile(
                  ctx,
                  icon: Icons.photo_library_rounded,
                  title: 'Galerie Photos',
                  subtitle: 'JPEG, PNG, WebP',
                  onTap: () {
                    Navigator.pop(ctx);
                    _pickImage(ImageSource.gallery);
                  },
                ),
                const SizedBox(height: SDSpacing.sm + 2),
                _buildAttachmentOptionTile(
                  ctx,
                  icon: Icons.camera_alt_rounded,
                  title: 'Prendre une Photo',
                  subtitle: 'Capture instantanée par l\'appareil',
                  onTap: () {
                    Navigator.pop(ctx);
                    _pickImage(ImageSource.camera);
                  },
                ),
                const SizedBox(height: SDSpacing.sm + 2),
                _buildAttachmentOptionTile(
                  ctx,
                  icon: Icons.description_rounded,
                  title: 'Document texte ou code',
                  subtitle: '.txt, .md, .csv, .json, .dart, .py',
                  onTap: () {
                    Navigator.pop(ctx);
                    _pickTextFile();
                  },
                ),
              ],
            ),
          ),
        );
      },
    );
  }

  Widget _buildAttachmentOptionTile(
    BuildContext context, {
    required IconData icon,
    required String title,
    required String subtitle,
    required VoidCallback onTap,
  }) {
    final colors = context.sdColors;

    return SDCard(
      variant: SDCardVariant.elevated,
      padding: const EdgeInsets.symmetric(horizontal: SDSpacing.lg, vertical: SDSpacing.md),
      borderRadius: SDRadius.md + 2,
      semanticLabel: '$title — $subtitle',
      onTap: () {
        HapticFeedback.selectionClick();
        onTap();
      },
      child: Row(
        children: [
          Container(
            padding: const EdgeInsets.all(10),
            decoration: BoxDecoration(
              color: colors.surfaceHighlight,
              borderRadius: BorderRadius.circular(SDRadius.md - 2),
            ),
            child: Icon(icon, color: colors.accent, size: 22),
          ),
          const SizedBox(width: SDSpacing.md + 2),
          Expanded(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(
                  title,
                  style: TextStyle(
                    color: colors.textPrimary,
                    fontSize: 14.5,
                    fontWeight: FontWeight.w600,
                  ),
                ),
                const SizedBox(height: 2),
                Text(
                  subtitle,
                  style: TextStyle(
                    color: colors.textMuted,
                    fontSize: 12,
                  ),
                ),
              ],
            ),
          ),
          Icon(
            Icons.arrow_forward_ios_rounded,
            size: 13,
            color: colors.textMuted,
          ),
        ],
      ),
    );
  }

  /// Sélection d'image via image_picker
  Future<void> _pickImage(ImageSource source) async {
    try {
      final XFile? picked = await _imagePicker.pickImage(
        source: source,
        maxWidth: 2048,
        maxHeight: 2048,
        imageQuality: 88,
      );
      if (picked == null) return;

      final size = await picked.length();
      if (size > _maxFileSizeBytes) {
        _showFeedbackSnackbar(
          'L\'image dépasse la taille maximale autorisée de 10 Mo.',
          isError: true,
        );
        return;
      }

      Uint8List? fileBytes;
      if (kIsWeb) {
        fileBytes = await picked.readAsBytes();
        if (fileBytes.isEmpty) {
          _showFeedbackSnackbar(
            'Impossible de lire le contenu de l\'image sélectionnée.',
            isError: true,
          );
          return;
        }
      }

      final fileName = picked.name.isNotEmpty
          ? picked.name
          : 'image_${DateTime.now().millisecondsSinceEpoch}.jpg';
      _uploadAndAddAttachment(
        filePath: kIsWeb ? '' : picked.path,
        fileName: fileName,
        fileType: 'image',
        mimeType: picked.mimeType ?? 'image/jpeg',
        fileSizeBytes: size,
        fileBytes: fileBytes,
      );
    } catch (e) {
      _showFeedbackSnackbar('Erreur lors de la sélection de l\'image: $e', isError: true);
    }
  }

  /// Sélection de fichier texte via file_picker
  Future<void> _pickTextFile() async {
    try {
      final result = await FilePicker.platform.pickFiles(
        type: FileType.custom,
        allowedExtensions: ['txt', 'md', 'csv', 'log'],
        withData: kIsWeb,
      );

      if (result == null || result.files.isEmpty) return;
      final pickedFile = result.files.first;

      String path = '';
      Uint8List? fileBytes;
      int size;

      if (kIsWeb) {
        fileBytes = pickedFile.bytes;
        if (fileBytes == null || fileBytes.isEmpty) {
          _showFeedbackSnackbar(
            'Impossible de lire le contenu du fichier sélectionné.',
            isError: true,
          );
          return;
        }
        size = pickedFile.size;
      } else {
        final localPath = pickedFile.path;
        if (localPath == null) return;
        path = localPath;
        size = pickedFile.size > 0
            ? pickedFile.size
            : await File(localPath).length();
      }

      if (size > _maxFileSizeBytes) {
        _showFeedbackSnackbar(
          'Le fichier texte dépasse la taille maximale autorisée de 10 Mo.',
          isError: true,
        );
        return;
      }

      final fileName = pickedFile.name;
      _uploadAndAddAttachment(
        filePath: path,
        fileName: fileName,
        fileType: 'text',
        mimeType: 'text/plain',
        fileSizeBytes: size,
        fileBytes: fileBytes,
      );
    } catch (e) {
      _showFeedbackSnackbar('Erreur lors de la sélection du fichier: $e', isError: true);
    }
  }

  /// Téléversement réel vers le backend Cloud et suivi d'état
  Future<void> _uploadAndAddAttachment({
    required String filePath,
    required String fileName,
    required String fileType,
    required String mimeType,
    required int fileSizeBytes,
    Uint8List? fileBytes,
  }) async {
    // Création d'un élément local temporaire
    final tempAttachment = ChatAttachment(
      id: 'local-${DateTime.now().millisecondsSinceEpoch}',
      userId: '',
      fileName: fileName,
      fileType: fileType,
      storagePath: '',
      mimeType: mimeType,
      fileSizeBytes: fileSizeBytes,
      createdAt: DateTime.now(),
      localPath: kIsWeb ? null : (filePath.isNotEmpty ? filePath : null),
      isUploading: true,
      hasError: false,
    );

    setState(() {
      _pendingAttachments.add(tempAttachment);
    });

    try {
      final uploaded = await _chatApi.uploadAttachment(
        filePath: filePath,
        fileName: fileName,
        conversationId: widget.conversationId,
        fileBytes: fileBytes,
        mimeType: mimeType,
      );

      if (!mounted) return;

      setState(() {
        final index = _pendingAttachments.indexOf(tempAttachment);
        if (index != -1) {
          if (uploaded != null) {
            _pendingAttachments[index] = ChatAttachment(
              id: uploaded.id,
              conversationId: uploaded.conversationId,
              messageId: uploaded.messageId,
              userId: uploaded.userId,
              fileName: uploaded.fileName,
              fileType: uploaded.fileType,
              storagePath: uploaded.storagePath,
              mimeType: uploaded.mimeType,
              fileSizeBytes: uploaded.fileSizeBytes,
              createdAt: uploaded.createdAt,
              url: uploaded.url,
              localPath: filePath,
              isUploading: false,
              hasError: false,
            );
          } else {
            _pendingAttachments[index].isUploading = false;
            _pendingAttachments[index].hasError = true;
            _pendingAttachments[index].errorMessage = 'Échec du téléversement';
          }
        }
      });
    } catch (e) {
      if (!mounted) return;
      setState(() {
        final index = _pendingAttachments.indexOf(tempAttachment);
        if (index != -1) {
          _pendingAttachments[index].isUploading = false;
          _pendingAttachments[index].hasError = true;
          _pendingAttachments[index].errorMessage = '$e';
        }
      });
    }
  }

  /// Suppression d'une pièce jointe avant l'envoi
  Future<void> _removeAttachment(ChatAttachment att) async {
    HapticFeedback.selectionClick();
    setState(() {
      _pendingAttachments.remove(att);
    });

    // Si déjà uploadée sur le serveur, la supprimer
    if (!att.id.startsWith('local-')) {
      await _chatApi.deleteAttachment(att.id);
    }
  }

  void _handleSend() {
    if (_voice.isListening) {
      _voice.stopListening();
    }

    // Vérifier si des uploads sont encore en cours
    final isStillUploading = _pendingAttachments.any((a) => a.isUploading);
    if (isStillUploading) {
      _showFeedbackSnackbar('Veuillez patienter pendant le téléversement des pièces jointes...');
      return;
    }

    final validAttachments = _pendingAttachments.where((a) => !a.hasError).toList();
    final text = _controller.text.trim();

    if ((text.isNotEmpty || validAttachments.isNotEmpty) && !widget.isStreaming) {
      final promptToSend = text.isNotEmpty
          ? text
          : (validAttachments.length == 1
              ? 'Analyse ce document : ${validAttachments.first.fileName}'
              : 'Analyse ces pièces jointes jointes au message');

      widget.onSend(promptToSend, validAttachments);

      _controller.clear();
      _textBeforeDictation = '';
      setState(() {
        _hasText = false;
        _pendingAttachments.clear();
      });
    }
  }

  Future<void> _openLiveVoice() async {
    if (widget.isStreaming || _isOpeningLiveVoice) return;
    _isOpeningLiveVoice = true;
    try {
      HapticFeedback.selectionClick();
      if (_voice.isListening) {
        await _voice.stopListening();
      }
      if (!mounted) return;
      if (widget.onOpenLiveVoice != null) {
        widget.onOpenLiveVoice!();
        return;
      }
      await Navigator.of(context).push<void>(
        MaterialPageRoute<void>(
          builder: (_) => LiveVoiceScreen(
            conversationId: widget.conversationId,
          ),
        ),
      );
    } finally {
      _isOpeningLiveVoice = false;
    }
  }

  @override
  Widget build(BuildContext context) {
    final colors = context.sdColors;
    final reduceMotion = context.sdReduceMotion;
    final isListening = _voice.isListening;
    final bool hasPendingAttachments = _pendingAttachments.isNotEmpty;
    final bool canSend = (_hasText || hasPendingAttachments) &&
        !_pendingAttachments.any((a) => a.isUploading);

    final isDark = context.isDarkMode;
    final bottomPadding = MediaQuery.paddingOf(context).bottom;

    return Container(
      color: Colors.transparent,
      child: Column(
        mainAxisSize: MainAxisSize.min,
        children: [
          // Bannière animée lorsque la dictée vocale est active
          if (isListening)
            Container(
              padding: const EdgeInsets.symmetric(horizontal: SDSpacing.lg, vertical: SDSpacing.sm),
              margin: const EdgeInsets.fromLTRB(SDSpacing.md + 2, SDSpacing.sm, SDSpacing.md + 2, 0),
              decoration: BoxDecoration(
                color: colors.surfaceHighlight.withValues(alpha: isDark ? 0.90 : 0.95),
                borderRadius: BorderRadius.circular(SDRadius.md),
                border: Border.all(
                  color: colors.accent.withValues(alpha: 0.6),
                  width: 1,
                ),
              ),
              child: Row(
                children: [
                  ScaleTransition(
                    scale: reduceMotion ? const AlwaysStoppedAnimation(1.0) : _pulseAnimation,
                    child: Container(
                      width: 10,
                      height: 10,
                      decoration: BoxDecoration(
                        color: colors.accent,
                        shape: BoxShape.circle,
                      ),
                    ),
                  ),
                  const SizedBox(width: SDSpacing.md - 2),
                  Expanded(
                    child: Text(
                      'Écoute vocale active... Parlez à SD CHAT AI',
                      style: TextStyle(
                        color: colors.accent,
                        fontSize: 12.5,
                        fontWeight: FontWeight.w600,
                      ),
                      maxLines: 1,
                      overflow: TextOverflow.ellipsis,
                    ),
                  ),
                  Semantics(
                    button: true,
                    label: 'Arrêter la dictée vocale',
                    child: InkWell(
                      onTap: () => _voice.stopListening(),
                      borderRadius: BorderRadius.circular(SDRadius.xs),
                      child: Padding(
                        padding: const EdgeInsets.symmetric(horizontal: 6, vertical: 2),
                        child: Text(
                          'Arrêter',
                          style: TextStyle(
                            color: colors.textSecondary,
                            fontSize: 12,
                            fontWeight: FontWeight.w500,
                          ),
                        ),
                      ),
                    ),
                  ),
                ],
              ),
            ),

          // Prévisualisation des pièces jointes en attente d'envoi
          if (hasPendingAttachments)
            Container(
              height: 72,
              margin: const EdgeInsets.fromLTRB(SDSpacing.md + 2, SDSpacing.sm, SDSpacing.md + 2, 2),
              child: ListView.separated(
                scrollDirection: Axis.horizontal,
                itemCount: _pendingAttachments.length,
                separatorBuilder: (context, index) => const SizedBox(width: SDSpacing.sm),
                itemBuilder: (context, index) {
                  final att = _pendingAttachments[index];
                  return _buildAttachmentPreviewChip(att);
                },
              ),
            ),

          // SD Floating Glass Dock
          Padding(
            padding: EdgeInsets.only(
              left: SDSpacing.md,
              right: SDSpacing.md,
              top: isListening ? 6 : SDSpacing.sm,
              bottom: bottomPadding + SDSpacing.sm,
            ),
            child: RepaintBoundary(
              child: Container(
                decoration: BoxDecoration(
                  borderRadius: BorderRadius.circular(28),
                  boxShadow: [
                    BoxShadow(
                      color: Colors.black.withValues(alpha: isDark ? 0.38 : 0.10),
                      blurRadius: 20,
                      offset: const Offset(0, 6),
                    ),
                  ],
                ),
                child: ClipRRect(
                  borderRadius: BorderRadius.circular(28),
                  child: BackdropFilter(
                    filter: ImageFilter.blur(
                      sigmaX: reduceMotion ? 0 : 12,
                      sigmaY: reduceMotion ? 0 : 12,
                    ),
                    child: AnimatedContainer(
                      duration: reduceMotion ? Duration.zero : SDMotion.fast,
                      curve: SDMotion.curve,
                      padding: const EdgeInsets.symmetric(
                        horizontal: SDSpacing.sm,
                        vertical: SDSpacing.xs,
                      ),
                      decoration: BoxDecoration(
                        color: colors.surface.withValues(alpha: isDark ? 0.72 : 0.84),
                        borderRadius: BorderRadius.circular(28),
                        border: Border.all(
                          color: isListening
                              ? colors.accent
                              : canSend
                                  ? colors.accent.withValues(alpha: 0.55)
                                  : colors.borderMedium.withValues(
                                      alpha: isDark ? 0.55 : 0.75,
                                    ),
                          width: isListening ? 1.2 : 0.9,
                        ),
                      ),
                      child: Row(
                crossAxisAlignment: CrossAxisAlignment.end,
                children: [
                  // Bouton pièce jointe 📎
                  Semantics(
                    button: true,
                    label: 'Joindre une image ou un fichier texte',
                    child: IconButton(
                      icon: const Icon(Icons.attach_file_rounded, size: 20),
                      color: hasPendingAttachments ? colors.accent : colors.textSecondary,
                      tooltip: 'Joindre une image ou un fichier texte',
                      onPressed: widget.isStreaming ? null : _showAttachmentOptions,
                    ),
                  ),

                  // Champ de saisie extensible
                  Expanded(
                    child: Padding(
                      padding: const EdgeInsets.symmetric(vertical: SDSpacing.sm),
                      child: Semantics(
                        textField: true,
                        label: 'Message à envoyer à SD CHAT AI',
                        child: TextField(
                          controller: _controller,
                          maxLines: 5,
                          minLines: 1,
                          textCapitalization: TextCapitalization.sentences,
                          style: TextStyle(
                            color: colors.textPrimary,
                            fontSize: 15,
                          ),
                          cursorColor: colors.accent,
                          decoration: InputDecoration(
                            hintText: isListening
                                ? 'Dictée en cours...'
                                : hasPendingAttachments
                                    ? 'Ajoutez un commentaire (optionnel)...'
                                    : 'Posez votre question à SD CHAT AI...',
                            hintStyle: TextStyle(
                              color: isListening ? colors.accent : colors.textMuted,
                              fontSize: 14.5,
                            ),
                            isDense: true,
                            contentPadding: EdgeInsets.zero,
                            border: InputBorder.none,
                          ),
                          onSubmitted: (_) => _handleSend(),
                        ),
                      ),
                    ),
                  ),

                  // Bouton dictée vocale 🎙️
                  Semantics(
                    button: true,
                    label: isListening ? 'Arrêter la dictée' : 'Activer la dictée vocale',
                    child: AnimatedContainer(
                      duration: reduceMotion ? Duration.zero : SDMotion.normal,
                      margin: const EdgeInsets.only(bottom: 2),
                      child: IconButton(
                        constraints: const BoxConstraints(minWidth: 36, minHeight: 36),
                        padding: const EdgeInsets.all(6),
                        icon: isListening
                            ? ScaleTransition(
                                scale: reduceMotion ? const AlwaysStoppedAnimation(1.0) : _pulseAnimation,
                                child: Container(
                                  padding: const EdgeInsets.all(6),
                                  decoration: BoxDecoration(
                                    color: colors.accent,
                                    shape: BoxShape.circle,
                                  ),
                                  child: Icon(
                                    Icons.mic_rounded,
                                    size: 18,
                                    color: colors.onAccent,
                                  ),
                                ),
                              )
                            : Icon(
                                Icons.mic_none_rounded,
                                size: 22,
                                color: colors.textSecondary,
                              ),
                        tooltip: isListening ? 'Arrêter la dictée' : 'Activer la dictée vocale',
                        onPressed: () {
                          HapticFeedback.selectionClick();
                          _toggleDictation();
                        },
                      ),
                    ),
                  ),

                  // Point d'entrée Live Voice (conversation vocale temps réel)
                  Semantics(
                    button: true,
                    enabled: !widget.isStreaming,
                    label: 'Ouvrir le mode Live Voice',
                    child: Container(
                      margin: const EdgeInsets.only(bottom: 2),
                      child: IconButton(
                        constraints: const BoxConstraints(minWidth: 36, minHeight: 36),
                        padding: const EdgeInsets.all(6),
                        icon: Icon(
                          Icons.graphic_eq_rounded,
                          size: 21,
                          color: widget.isStreaming ? colors.textMuted : colors.accent,
                        ),
                        tooltip: 'Mode Live Voice',
                        onPressed: widget.isStreaming ? null : _openLiveVoice,
                      ),
                    ),
                  ),

                  // Bouton d'envoi ou stop
                  AnimatedContainer(
                    duration: reduceMotion ? Duration.zero : SDMotion.normal,
                    margin: const EdgeInsets.only(bottom: 3),
                    child: widget.isStreaming
                        ? Semantics(
                            button: true,
                            label: 'Arrêter la génération',
                            child: IconButton(
                              icon: Container(
                                width: 32,
                                height: 32,
                                decoration: BoxDecoration(
                                  color: colors.surfaceHighlight,
                                  shape: BoxShape.circle,
                                  border: Border.all(color: colors.accent, width: 1.2),
                                ),
                                child: Center(
                                  child: Icon(
                                    Icons.stop_rounded,
                                    size: 16,
                                    color: colors.accent,
                                  ),
                                ),
                              ),
                              tooltip: 'Arrêter la génération',
                              onPressed: () {
                                HapticFeedback.lightImpact();
                                widget.onStop?.call();
                              },
                            ),
                          )
                        : Semantics(
                            button: true,
                            enabled: canSend,
                            label: 'Envoyer le message',
                            child: IconButton(
                              icon: Container(
                                width: 34,
                                height: 34,
                                decoration: BoxDecoration(
                                  color: canSend ? colors.accent : colors.surfaceHighlight,
                                  shape: BoxShape.circle,
                                ),
                                child: Center(
                                  child: Icon(
                                    Icons.arrow_upward_rounded,
                                    size: 19,
                                    color: canSend ? colors.onAccent : colors.textMuted,
                                  ),
                                ),
                              ),
                              tooltip: 'Envoyer',
                              onPressed: canSend
                                  ? () {
                                      HapticFeedback.lightImpact();
                                      _handleSend();
                                    }
                                  : null,
                            ),
                          ),
                  ),
                ],
                      ),
                    ),
                  ),
                ),
              ),
            ),
          ),
        ],
      ),
    );
  }

  /// Miniature pour chaque pièce jointe en attente avec jauge d'upload et bouton ✕
  Widget _buildAttachmentPreviewChip(ChatAttachment att) {
    final colors = context.sdColors;

    return Container(
      width: 140,
      decoration: BoxDecoration(
        color: colors.surface,
        borderRadius: BorderRadius.circular(SDRadius.md - 2),
        border: Border.all(
          color: att.hasError ? colors.error.withValues(alpha: 0.7) : colors.borderMedium,
          width: 0.8,
        ),
      ),
      child: Stack(
        children: [
          Padding(
            padding: const EdgeInsets.all(SDSpacing.sm),
            child: Row(
              children: [
                if (att.isImage && att.localPath != null && File(att.localPath!).existsSync())
                  ClipRRect(
                    borderRadius: BorderRadius.circular(SDRadius.xs),
                    child: Image.file(
                      File(att.localPath!),
                      width: 42,
                      height: 42,
                      fit: BoxFit.cover,
                    ),
                  )
                else
                  Container(
                    width: 42,
                    height: 42,
                    decoration: BoxDecoration(
                      color: colors.surfaceHighlight,
                      borderRadius: BorderRadius.circular(SDRadius.xs),
                    ),
                    child: Icon(
                      att.isImage ? Icons.image_rounded : Icons.description_rounded,
                      color: colors.accent,
                      size: 22,
                    ),
                  ),
                const SizedBox(width: SDSpacing.sm),
                Expanded(
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    mainAxisAlignment: MainAxisAlignment.center,
                    children: [
                      Text(
                        att.fileName,
                        style: TextStyle(
                          color: colors.textPrimary,
                          fontSize: 11.5,
                          fontWeight: FontWeight.w600,
                        ),
                        maxLines: 1,
                        overflow: TextOverflow.ellipsis,
                      ),
                      const SizedBox(height: 2),
                      Text(
                        att.hasError
                            ? 'Erreur'
                            : att.isUploading
                                ? 'Envoi...'
                                : att.formattedSize,
                        style: TextStyle(
                          color: att.hasError ? colors.error : colors.textMuted,
                          fontSize: 10,
                        ),
                      ),
                    ],
                  ),
                ),
              ],
            ),
          ),
          if (att.isUploading)
            Positioned.fill(
              child: Container(
                decoration: BoxDecoration(
                  color: Colors.black.withValues(alpha: 0.45),
                  borderRadius: BorderRadius.circular(SDRadius.md - 2),
                ),
                child: Center(
                  child: SizedBox(
                    width: 20,
                    height: 20,
                    child: CircularProgressIndicator(
                      strokeWidth: 2,
                      color: colors.accent,
                    ),
                  ),
                ),
              ),
            ),
          Positioned(
            top: 2,
            right: 2,
            child: Semantics(
              button: true,
              label: 'Retirer la pièce jointe ${att.fileName}',
              child: InkWell(
                onTap: () => _removeAttachment(att),
                borderRadius: BorderRadius.circular(SDRadius.md),
                child: Container(
                  padding: const EdgeInsets.all(2),
                  decoration: BoxDecoration(
                    color: colors.surfaceHighlight,
                    shape: BoxShape.circle,
                    border: Border.all(color: colors.borderMedium, width: 0.5),
                  ),
                  child: Icon(
                    Icons.close_rounded,
                    size: 14,
                    color: colors.textSecondary,
                  ),
                ),
              ),
            ),
          ),
        ],
      ),
    );
  }
}
