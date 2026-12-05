const service = require('../../services/food-service')
const storage = require('../../utils/storage')
const nav = require('../../utils/helpers')
const config = require('../../utils/config')

Page({
  data: { brand: config.brand, count: 0, recent: [], totalRecent: 0, expanded: false, demoNote: config.demoNote },
  onShow() {
    nav.selectTab(this, 'profile')
    this.refresh()
  },
  refresh() {
    const browsed = service.getSavedFoods('browsed')
    this.setData({
      count: service.getSavedFoods('favorites').length, totalRecent: browsed.length,
      recent: this.data.expanded ? browsed : browsed.slice(0, 3)
    })
  },
  favorites() { wx.switchTab({ url: config.paths.favorites }) },
  myPosts() { nav.open('myPosts') },
  toggleRecent() { this.setData({ expanded: !this.data.expanded }); this.refresh() },
  open(event) { nav.detail(event.currentTarget.dataset.id) },
  about() {
    wx.showModal({
      title: '关于' + config.brand, content: 'Campus Food Guide · 校园周边美食发现。当前版本使用演示数据，收藏和浏览记录保存在本机。',
      showCancel: false, confirmText: '知道了'
    })
  },
  feedback() {
    wx.showModal({
      title: '意见反馈', editable: true, placeholderText: '写下你的建议（保存在本机）',
      success: ({ confirm, content }) => {
        if (!confirm || !content || !content.trim()) return
        if (storage.remember('feedback', content.trim().slice(0, 400), 10)) {
          wx.showToast({ title: '反馈已保存在本机', icon: 'none' })
        }
      }
    })
  }
})
