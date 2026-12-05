const { preview } = require('../../services/post-images')
Component({
  properties: { images: { type: Array, observer() { this.setData({ current: 0 }) } }, label: String },
  data: { current: 0 },
  methods: {
    update(event) { this.setData({ current: event.detail.current }) },
    preview(event) { preview(this.data.images, Number(event.currentTarget.dataset.index)) }
  }
})
