const posts = require('../../services/post-service')
const catalog = require('../../services/food-service')
const nav = require('../../utils/helpers')
const config = require('../../utils/config')

Page({
  data: { item: null, store: null, dish: null, saved: false },
  onLoad(options) { this.id = nav.safeDecode(options.id) },
  onShow() {
    const item = posts.get(this.id)
    this.setData({ item, saved: posts.isFavorite(this.id),
      store: item && item.storeId ? catalog.getStore(item.storeId) : null,
      dish: item && item.dishId ? catalog.getFoodDetail(item.dishId) : null })
  },
  openStore() { nav.open('store', this.data.store.id) },
  openDish() { nav.detail(this.data.dish.id) },
  favorite() { this.setData({ saved: posts.toggleFavorite(this.id) }) },
  share() {
    wx.showModal({ title: '仅本机可见', content: '这篇笔记保存在当前设备。可复制笔记文字，选择要分享的内容。', confirmText: '复制文字',
      success: ({ confirm }) => {
        if (confirm && this.data.item) wx.setClipboardData({ data: this.data.item.title + '\n\n' + this.data.item.body,
          fail() { wx.showToast({ title: '复制失败，请重试', icon: 'none' }) } })
      } })
  },
  manage() {
    wx.showActionSheet({
      itemList: ['编辑笔记', '删除笔记'],
      success: ({ tapIndex }) => {
        if (tapIndex === 0) nav.open('compose', this.id)
        else this.remove()
      }
    })
  },
  remove() {
    wx.showModal({ title: '删除这篇笔记？', content: '笔记和对应草稿将从本机移除。', confirmText: '删除', confirmColor: '#ad3d2b',
      success: ({ confirm }) => {
        if (confirm && posts.remove(this.id)) {
          this.setData({ item: null })
          wx.showToast({ title: '笔记已删除', icon: 'none' })
          wx.navigateBack({ fail: () => this.discover() })
        }
      } })
  },
  discover() { wx.switchTab({ url: config.paths.discover }) }
})
