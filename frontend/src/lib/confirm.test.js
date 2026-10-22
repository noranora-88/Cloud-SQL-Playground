import { describe, it, expect, beforeEach } from 'vitest'
import { confirmStore, confirmModal } from './confirm.js'

describe('confirmStore and confirmModal', () => {
  beforeEach(() => {
    confirmStore.clear()
  })

  it('resolves true when confirmed and false when cancelled', async () => {
    const promise1 = confirmModal('ลบข้อมูลหรือไม่?')
    expect(confirmStore.get()).not.toBeNull()
    expect(confirmStore.get().message).toBe('ลบข้อมูลหรือไม่?')
    confirmStore.get().close(true)
    const res1 = await promise1
    expect(res1).toBe(true)
    expect(confirmStore.get()).toBeNull()

    const promise2 = confirmModal({ message: 'ยกเลิกหรือไม่?', danger: true })
    expect(confirmStore.get().danger).toBe(true)
    confirmStore.get().close(false)
    const res2 = await promise2
    expect(res2).toBe(false)
    expect(confirmStore.get()).toBeNull()
  })

  it('stacks concurrent dialogs without dropping or hanging previous callers', async () => {
    let order = []
    const firstPromise = confirmModal({ message: 'ยืนยัน Reset ข้อมูล' }).then((res) => {
      order.push(`first:${res}`)
      return res
    })

    expect(confirmStore.get().message).toBe('ยืนยัน Reset ข้อมูล')

    // Second dialog arrives while first is still pending (e.g. Auth expiry warning)
    const secondPromise = confirmModal({ message: 'เซสชันใกล้หมดอายุ' }).then((res) => {
      order.push(`second:${res}`)
      return res
    })

    // Active top dialog is the second one
    expect(confirmStore.get().message).toBe('เซสชันใกล้หมดอายุ')

    // Close second dialog with false
    confirmStore.get().close(false)
    const secondRes = await secondPromise
    expect(secondRes).toBe(false)

    // First dialog is revealed and becomes active again
    expect(confirmStore.get()).not.toBeNull()
    expect(confirmStore.get().message).toBe('ยืนยัน Reset ข้อมูล')

    // Close first dialog with true
    confirmStore.get().close(true)
    const firstRes = await firstPromise
    expect(firstRes).toBe(true)

    expect(order).toEqual(['second:false', 'first:true'])
    expect(confirmStore.get()).toBeNull()
  })
})
