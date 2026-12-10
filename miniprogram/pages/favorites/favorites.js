const service = require('../../services/food-service')
const nav = require('../../utils/helpers')
const posts = require('../../services/post-service')
const config = require('../../utils/config')

Page({
  data: { items: [], notes: [], tab: 'food', demoNote: config.demoNote },
  onShow() { nav.selectTab(this, 'favorites'); this.refresh() },
  refresh() { this.setData({ items: service.getSavedFoods('favorites'), notes: posts.list({ favorite: true }) }) },
  select(event) { this.setData({ tab: event.currentTarget.dataset.tab }) },
  open(event) { nav.detail(event.currentTarget.dataset.id) },
  remove(event) {
    service.toggleFavorite(event.currentTarget.dataset.id)
    this.refresh()
  },
  explore() { wx.switchTab({ url: config.paths.home }) }
})
