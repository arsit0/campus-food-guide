const catalog = require('../../services/food-service')
const posts = require('../../services/post-service')
const nav = require('../../utils/helpers')
const config = require('../../utils/config')
const { navigateToStore } = require('../../services/store-location')

Page({
  data: { store: null, images: [], dishes: [], notes: [], demoNote: config.demoNote },
  onLoad(options) {
    const store = catalog.getStore(nav.safeDecode(options.id))
    if (store) this.setData({ store, images: [store.coverImage, ...store.environmentImages].filter(Boolean),
      dishes: catalog.getStoreFoods(store.id) })
  },
  onShow() {
    if (this.data.store) this.setData({ notes: posts.list({ storeId: this.data.store.id }) })
  },
  openDish(event) { nav.detail(event.detail) },
  navigate() { navigateToStore(this.data.store) },
  home() { wx.switchTab({ url: config.paths.home }) }
})
