const food = require('../../services/food-service')
const storage = require('../../utils/storage')
const config = require('../../utils/config')
const nav = require('../../utils/helpers')
const posts = require('../../services/post-service')
const batch = 6

Page({
  data: {
    brand: config.brand, campuses: config.campuses, categories: config.categories, demoNote: config.demoNote,
    channels: ['推荐', '附近', '最新', '平价'], category: '全部', channel: '推荐',
    campus: 0, tag: '', limit: batch, columns: [], saved: {}, top: 20, header: 44,
    featured: null, latestNote: null, hasMore: false, loading: false, total: 0
  },
  onLoad() {
    const capsule = wx.getMenuButtonBoundingClientRect()
    const { statusBarHeight = 20 } = wx.getWindowInfo ? wx.getWindowInfo() : wx.getSystemInfoSync()
    const header = capsule.height ? capsule.height + 2 * (capsule.top - statusBarHeight) : 44
    this.setData({ top: statusBarHeight, header })
  },
  onShow() {
    nav.selectTab(this, 'home')
    this.setData({ campus: food.getCampus(), saved: nav.favoriteLookup(storage.read('favorites')) })
    this.refresh()
  },
  refresh() {
    const { channel, category, tag, campus, limit } = this.data
    const list = food.getFoodList({ channel, category, tag, campus })
    this.setData({
      columns: nav.waterfall(list.slice(0, limit)), latestNote: posts.list()[0] || null,
      hasMore: list.length > limit, total: list.length,
      featured: food.getFoodList({ campus, tag: '高性价比' })[0] || null
    })
  },
  reset(patch = {}) {
    clearTimeout(this.loadTimer)
    this.setData({ ...patch, limit: batch, loading: false })
    this.refresh()
  },
  onUnload() { clearTimeout(this.loadTimer) },
  onPullDownRefresh() {
    try {
      this.reset({ saved: nav.favoriteLookup(storage.read('favorites')) })
    } finally {
      wx.stopPullDownRefresh()
    }
  },
  onReachBottom() {
    if (!this.data.hasMore || this.data.loading) return
    this.setData({ loading: true })
    this.loadTimer = setTimeout(() => {
      this.setData({ limit: this.data.limit + batch, loading: false })
      this.refresh()
    }, 260)
  },
  chooseCampus() {
    wx.showActionSheet({
      itemList: config.campuses,
      success: ({ tapIndex }) => {
        if (storage.write('campus', tapIndex)) this.reset({ campus: tapIndex })
      }
    })
  },
  chooseChannel(event) { this.reset({ channel: event.currentTarget.dataset.value }) },
  chooseCategory(event) { this.reset({ category: event.currentTarget.dataset.value, tag: '' }) },
  chooseTag(event) { this.reset({ tag: event.detail, category: '全部' }) },
  clearTag() { this.reset({ tag: '' }) },
  clearFilters() { this.reset({ tag: '', category: '全部' }) },
  openSearch() { nav.search() },
  openFeatured() { nav.detail(this.data.featured.id) },
  openFood(event) { nav.detail(event.detail) },
  favorite(event) { this.setData({ saved: nav.favoriteLookup(food.toggleFavorite(event.detail)) }) }
})
