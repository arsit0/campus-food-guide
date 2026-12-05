const nav = require('../../utils/helpers')
const posts = require('../../services/post-service')

Page({
  data: { columns: [], count: 0 },
  onShow() {
    nav.selectTab(this, 'discover')
    const notes = posts.list()
    this.setData({ columns: nav.waterfall(notes, 166), count: notes.length })
  },
  compose() { nav.open('compose') }
})
