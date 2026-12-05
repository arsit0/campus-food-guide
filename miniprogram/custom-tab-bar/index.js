const { paths } = require('../utils/config')

Component({
  data: {
    selected: 'home',
    items: [
      { key: 'home', label: '首页' },
      { key: 'discover', label: '发现' }, { key: 'compose', label: '发布笔记' },
      { key: 'favorites', label: '收藏' },
      { key: 'profile', label: '我的' }
    ]
  },
  methods: {
    publish() {
      if (this.opening) return
      this.opening = true
      wx.navigateTo({ url: paths.compose, complete: () => { this.opening = false } })
    },
    switchTab(event) {
      const key = event.currentTarget.dataset.key
      if (key !== this.data.selected) wx.switchTab({ url: paths[key] })
    }
  }
})
