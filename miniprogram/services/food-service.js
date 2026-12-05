const foods = require('../utils/mock-data')
const stores = require('../utils/mock-stores')
const storage = require('../utils/storage')

const idOf = value => value == null ? '' : String(value)

function getCampus() { return storage.read('campus', 0) }

function distanceOf(store, campus) {
  return store && (store.distances[campus] ?? store.distances[0])
}

function priceLabel(value, suffix = '') {
  return typeof value === 'number' && Number.isFinite(value) && value >= 0 ? '¥' + value + suffix : '价格待确认'
}

function getStore(id, campus = getCampus()) {
  const store = stores.find(item => idOf(item.id) === idOf(id))
  if (!store) return null
  const distanceMeters = distanceOf(store, campus)
  return { ...store, distanceMeters, distance: Number.isFinite(distanceMeters) ? distanceMeters + ' m' : '',
    spendLabel: priceLabel(store.averageSpend, ' / 人') }
}

function describe(food, campus) {
  const store = getStore(food.storeId, campus)
  const unitPrice = Object.prototype.hasOwnProperty.call(food, 'unitPrice') ? food.unitPrice : food.dishPrice ?? food.price
  return { ...food, id: idOf(food.dishId ?? food.foodId ?? food.id), unitPrice, dishPriceLabel: priceLabel(unitPrice),
    shopName: store ? store.name : (food.shopName || '门店待确认'),
    distanceMeters: store ? store.distanceMeters : Infinity, distance: store ? store.distance : '' }
}

function matches(keyword, fields) {
  const content = fields.join(' ').toLowerCase()
  return keyword.toLowerCase().trim().split(/\s+/).every(term => content.includes(term))
}

function getFoodList({ channel = '推荐', category = '全部', keyword = '', tag = '', campus = getCampus() } = {}) {
  const list = foods.map(item => describe(item, campus)).filter(food =>
    (!food.navigationTest || Boolean(keyword.trim())) && (category === '全部' || food.category === category) && (!tag || food.tags.includes(tag)) &&
    matches(keyword, [food.name, food.shopName, food.category, food.cuisine, food.description, ...food.tags]))
  const sorts = {
    推荐: (a, b) => b.likeCount - a.likeCount,
    附近: (a, b) => a.distanceMeters - b.distanceMeters,
    最新: (a, b) => b.publishedOrder - a.publishedOrder,
    平价: (a, b) => (a.unitPrice ?? Infinity) - (b.unitPrice ?? Infinity) || b.likeCount - a.likeCount
  }
  return list.sort(sorts[channel] || sorts.推荐)
}

function getFoodDetail(id) {
  const food = foods.find(item => idOf(item.dishId ?? item.foodId ?? item.id) === idOf(id))
  return food ? describe(food, getCampus()) : null
}

function getStoreFoods(storeId, excludeId) {
  return getStore(storeId) ? foods.filter(item => idOf(item.storeId) === idOf(storeId))
    .map(item => describe(item, getCampus())).filter(item => item.id !== idOf(excludeId)) : []
}

function searchStores(keyword = '') {
  return stores.filter(item => (!item.navigationTest || Boolean(keyword.trim())) && matches(keyword, [item.name, item.address])).map(item => getStore(item.id))
}

function getSavedFoods(key) {
  return storage.read(key).map(getFoodDetail).filter(Boolean)
}

function toggleFavorite(id) {
  const saved = storage.read('favorites')
  const next = saved.some(value => idOf(value) === idOf(id)) ? saved.filter(value => idOf(value) !== idOf(id)) : [id, ...saved]
  return storage.write('favorites', next) ? next : saved
}

module.exports = { getCampus, getFoodList, getFoodDetail, getStore, getStoreFoods, searchStores, getSavedFoods, toggleFavorite }
