const rows = [
  ['红油牛肉面', '正餐', 22, '红汤够香，牛肉炖得软，下课后来一碗刚刚好。', ['下课就吃', '微辣'], 298, 176],
  ['手打柠檬茶', '奶茶', 13, '一口清爽的柠檬香，适合边走边喝。', ['清爽解腻', '十几块'], 232, 142],
  ['韭菜鲜肉饺', '小吃', 16, '薄皮裹着鲜肉，蘸一口醋就很过瘾。', ['十几块', '下课就吃'], 238, 108],
  ['孜然羊肉串', '烧烤', 36, '炭火香加一把孜然，适合约朋友分着吃。', ['适合聚餐', '夜间营业'], 304, 134],
  ['草莓奶油蛋糕', '甜品', 24, '草莓的酸和奶油的甜搭得刚好。', ['下午茶', '清爽解腻'], 300, 120],
  ['冰拿铁', '咖啡', 19, '奶香圆润，留一点咖啡的坚果尾韵。', ['下午茶', '十几块'], 246, 100],
  ['番茄牛肉锅', '火锅', 46, '番茄汤先喝一碗，牛肉和蔬菜慢慢涮。', ['适合聚餐', '暖胃'], 298, 114],
  ['石锅拌饭', '正餐', 28, '拌开热气和酱香，最后留一口脆锅巴。', ['韩料', '微辣'], 242, 102],
  ['脆皮鸡腿饭', '快餐', 21, '脆鸡腿配热米饭，课间也能好好吃饱。', ['下课就吃', '高性价比'], 282, 96],
  ['黑糖珍珠奶茶', '奶茶', 17, '软糯珍珠配鲜奶，少冰也能喝到黑糖香。', ['下午茶', '十几块'], 248, 90],
  ['葱香手抓饼', '小吃', 9, '外层酥脆，葱香趁热吃最明显。', ['高性价比', '下课就吃'], 238, 84],
  ['晚安红油馄饨', '夜宵', 18, '晚课后补一碗，薄皮鲜馅泡着红油香。', ['夜间营业', '微辣'], 296, 79]
]

const cuisines = ['川味', '茶饮', '中式', '西北风味', '烘焙', '咖啡', '中式火锅', '韩式', '中式', '茶饮', '中式', '川味']

const foods = rows.map((row, index) => {
  const [name, category, unitPrice, description, tags, imageHeight, likeCount] = row
  const number = String(index + 1).padStart(2, '0')
  const coverImage = '/assets/images/food-' + number + '.jpg'
  return {
    id: 'food_' + number, storeId: index === 11 ? 'store_01' : 'store_' + number, name, category, cuisine: cuisines[index], unitPrice, description, tags,
    imageHeight, likeCount, coverImage, images: [coverImage, '/assets/images/food-' + number + '-detail.jpg'],
    publishedOrder: (index + 7) % rows.length,
    isDemo: true
  }
})

module.exports = [...foods, require('./navigation-test-data').dish]
