# 美食演示图片

- `food-01.jpg` 至 `food-12.jpg` 是卡片封面。对应的 `food-01-detail.jpg` 至 `food-12-detail.jpg` 是详情相册的第二张图。
- 图片均由内置 OpenAI ImageGen 按本项目描述生成，随后分割并压缩为本地 JPEG。图片用于项目演示，未使用第三方商家照片、品牌素材或用户上传照片。图像仅作示意。
- 菜品与图片的对应关系维护在 `../../utils/mock-data.js`。替换为采集照片时，请一并记录拍摄者、授权范围及来源，并更新演示标记。

## 生成提示词

封面使用同一提示模板，按以下三组题材各生成一张四格图。

> Generate a single square 2 by 2 food photography contact sheet, four equal flush quadrants with perfectly straight boundaries at 50%, NO frames gutters lines text or graphics. Reading order exactly: [group]. Each tile is a standalone photographic image with dish centered and filling frame, distinct tabletop and camera angle, appetizing student restaurant portions, natural window light, tactile editorial magazine photography, warm cream backgrounds mixed with darker wood. Do not blend the four photos.

1. spicy beef noodle soup, iced lemon tea, pork and chive dumplings, grilled cumin lamb skewers
2. strawberry cream cake, iced latte, tomato beef hot pot, Korean bibimbap
3. fried chicken rice bowl, brown sugar milk tea, scallion pancake, late-night chili wontons

详情补图使用以下提示，保留前三行。

> A square 4x4 contact sheet of exactly 16 equal photos with very straight even divisions every 25% and no gutters or text. Editorial local Chinese street restaurant food photography, second alternate close angle, authentic dish look, tactile macro details. Order by rows: row 1 spicy beef noodle soup, iced lemon tea, pork chive dumplings, cumin lamb skewers; row 2 strawberry cake, iced latte, tomato beef hot pot, Korean bibimbap; row 3 fried chicken thigh rice bowl, brown sugar pearl milk tea, scallion pancake, red oil wontons; row 4 ceramic tea cup, empty cream plate, neutral table top, wooden chopsticks. Keep each dish completely distinct within its own cell.
