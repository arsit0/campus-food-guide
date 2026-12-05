const targetLatitude = '22.80'
const targetLongitude = '113.96'

const store = {
  id: 'store_navigation_test',
  name: '必胜客',
  latitude: Number(targetLatitude),
  longitude: Number(targetLongitude),
  latitudeText: targetLatitude,
  longitudeText: targetLongitude,
  coordinateSystem: 'GCJ-02',
  locationVerified: false,
  navigationTest: true,
  isDemo: true,
  distances: [],
  address: '',
  openingHours: '',
  averageSpend: null,
  description: '微信地图测试门店。坐标由用户提供，暂按 GCJ-02 处理，精度和实际门店位置待核验。',
  environmentImages: []
}

const dish = {
  id: 'food_navigation_test',
  storeId: store.id,
  name: '披萨（导航测试菜品）',
  category: '正餐',
  cuisine: '西式',
  unitPrice: null,
  description: '用于检查微信地图调用。目标点的坐标系与门店位置均未核验。',
  tags: ['导航测试'],
  images: [],
  imageHeight: 244,
  likeCount: 0,
  publishedOrder: 0,
  isDemo: true,
  navigationTest: true
}

function isNavigationTestStore(candidate) {
  return Boolean(candidate && candidate.id === store.id && candidate.navigationTest === true &&
    candidate.coordinateSystem === store.coordinateSystem &&
    candidate.latitude === store.latitude && candidate.longitude === store.longitude)
}

module.exports = { store, dish, isNavigationTestStore }
