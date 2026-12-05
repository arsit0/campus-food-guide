const catalog = require('../../services/food-service')
const storage = require('../../utils/storage')
const nav = require('../../utils/helpers')
const { demoNote, paths, brand } = require('../../utils/config')
const { navigateToStore } = require('../../services/store-location')

Page({
  data: { item: null, store: null, saved: false, other: [], demoNote },
  onLoad(options) {
    const item = catalog.getFoodDetail(nav.safeDecode(options.id))
    if (!item) return
    const store = catalog.getStore(item.storeId)
    this.setData({ item, store, other: catalog.getStoreFoods(item.storeId, item.id) })
    storage.remember('browsed', item.id, 20)
  },
  onShow() {
    if (this.data.item) this.setData({ saved: storage.read('favorites').map(String).includes(this.data.item.id) })
  },
  favorite() {
    const { item } = this.data
    const saved = catalog.toggleFavorite(item.id).map(String).includes(item.id)
    if (saved !== this.data.saved) wx.showToast({ title: saved ? '已收藏' : '已取消收藏', icon: 'none' })
    this.setData({ saved })
  },
  onShareAppMessage() {
    const { item } = this.data
    return item ? { title: item.name + ' · ' + brand + '（演示）', path: nav.route('detail', item.id) } :
      { title: brand, path: paths.home }
  },
  openStore() { nav.open('store', this.data.store.id) },
  navigate() { navigateToStore(this.data.store) },
  openOther(event) { wx.redirectTo({ url: nav.route('detail', event.detail) }) },
  openTag(event) { nav.search({ tag: event.currentTarget.dataset.tag }) },
  home() { wx.switchTab({ url: paths.home }) }
})
