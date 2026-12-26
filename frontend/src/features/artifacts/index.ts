/** 产物 feature：产物中心页、产物卡片与产物/上传接口。 */
export { ArtifactsPage } from './ArtifactsPage';
export { ArtifactCard } from './ArtifactCard';
export { artifactTypeStyle, stripExtension } from './type-style';
export { ArtifactActions } from './components/ArtifactActions';
export { ArtifactPreviewModal } from './components/ArtifactPreviewModal';
export { ArtifactInlinePreview } from './components/ArtifactInlinePreview';
export {
  PREVIEW_WIDTH_OPTIONS,
  PREVIEW_WIDTH_STORAGE_KEY,
  DEFAULT_PREVIEW_WIDTH,
  PREVIEW_REST_WIDTH,
  PREVIEW_SLIDE_MS,
  PREVIEW_SLIDE_SETTLE_MS,
  PREVIEW_SLIDE_EASING,
  readPreviewWidth,
  writePreviewWidth,
} from './preview-width';
export type { PreviewPanelWidth } from './preview-width';
export {
  artifactsApi,
  ACCEPTED_UPLOAD_EXTENSIONS,
  MAX_UPLOAD_BYTES,
  MAX_MEDIA_BYTES,
  maxUploadBytesForFile,
  ARTIFACT_TYPES,
  ARTIFACT_TYPE_LABELS,
  artifactTypeTone,
  uploadTypeLabel,
} from './api';
export type { ArtifactListQuery, ArtifactListData, UploadResult, ThreadFileListData } from './api';
