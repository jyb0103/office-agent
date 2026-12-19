# 蒙版实现的开源参考（R84）

实现文件：`backend/app/services/ppt_masks.py`、`backend/app/services/ppt_brand.py`。
只借鉴公开仓库的设计思路与 OOXML 语义，代码为本项目独立实现，未复制第三方源码。

| 仓库 | 许可 | 借鉴点 | 链接 |
| --- | --- | --- | --- |
| `pipipi-pikachu/PPTist` | MIT | 图片裁剪形状集合（圆角矩形/椭圆/平行四边形/五边形/菱形/星形/箭头等）与 `colorMask` 叠色思路 | https://github.com/pipipi-pikachu/PPTist — `src/configs/imageClip.ts`、`src/hooks/useExport.ts`、`doc/AI_PPT_SCHEMA.md` |
| `shbernal/pptx-ts` | MIT | clip shape + `sizing: cover`：按目标框比例只裁源图、不拉伸 | https://github.com/shbernal/pptx-ts — `src/clip.ts` |
| `XinaTian/MROffice` | AGPL-3.0（仅参考，不复制） | PowerPoint「裁剪为形状」的 OOXML 语义：`p:spPr/a:prstGeom@prst` 控制图片几何 | https://github.com/XinaTian/MROffice — `packages/slides/src/web/lib/presentation-picture-crop-shape.ts` |
| `shiwenwen/hope-agent` | 开源参考 | `p:pic` / `p:blipFill` 的 OOXML 结构写法 | https://github.com/shiwenwen/hope-agent — `skills/office-pptx/scripts/build_pptx.py` |

## 落地映射

- **裁剪为形状**：`apply_shape_mask()` 写入 `a:prstGeom@prst`（roundRect / ellipse / parallelogram / hexagon / pentagon / chevron / homePlate / snip1Rect / round2SameRect / triangle / star5），圆角用 `a:avLst/a:gd name="adj"` 控制。
- **cover 裁剪**：`cover_crop_fractions()` + `set_picture_cover_crop()` 设置 `crop_left/top/right/bottom`，保持主体比例。
- **colorMask / 渐变遮罩**：`add_mask_overlay()` 在图片同框叠加同形状的半透明色块或 `a:gradFill` 多段渐变，避免文字压图看不清。
- **宣传编排**：`ppt_brand.py` 按本次输入现场抽取主体、检索实拍与机构标识，将蒙版用于动态标识锁合、封面照片墙、章节实景卡、结尾映像与内容页模板图替换；不预置本地学校/菜系/文旅素材包，也不按题材分类。