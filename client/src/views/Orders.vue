<template>
  <div class="orders">
    <div class="page-header">
      <div class="page-header-text">
        <h1>{{ t('orders.title') }}</h1>
        <p>{{ t('orders.description') }}</p>
      </div>
    </div>

    <!-- Submitted (restock) orders: separate fetch, independent of the global filters and of the
         page-level loading/error state below, so it is declared outside that v-if chain -->
    <div class="card">
      <div class="card-header">
        <h3 class="card-title">{{ t('orders.submittedOrders') }} ({{ submittedOrders.length }})</h3>
      </div>
      <div v-if="submittedLoading" class="loading">{{ t('common.loading') }}</div>
      <div v-else-if="submittedError" class="error">{{ submittedError }}</div>
      <div v-else-if="submittedOrders.length === 0" class="empty-state">{{ t('orders.noSubmittedOrders') }}</div>
      <div v-else class="table-container">
        <table class="orders-table">
          <thead>
            <tr>
              <th class="col-order-number">{{ t('orders.table.orderNumber') }}</th>
              <th class="col-date">{{ t('orders.table.orderDate') }}</th>
              <th class="col-items">{{ t('orders.table.items') }}</th>
              <th class="col-value">{{ t('orders.table.totalValue') }}</th>
              <th class="col-status">{{ t('orders.table.status') }}</th>
              <th class="col-lead">{{ t('orders.leadTime') }}</th>
              <th class="col-date">{{ t('orders.estimatedDelivery') }}</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="order in submittedOrders" :key="order.id">
              <td class="col-order-number"><strong>{{ order.order_number }}</strong></td>
              <td class="col-date">{{ formatDate(order.order_date) }}</td>
              <td class="col-items">
                <details class="items-details">
                  <summary class="items-summary">
                    {{ t('orders.itemsCount', { count: order.items.length }) }}
                  </summary>
                  <div class="items-dropdown">
                    <div v-for="item in order.items" :key="item.sku" class="item-entry">
                      <span class="item-name">{{ translateProductName(item.name) }}</span>
                      <span class="item-meta">{{ t('orders.quantity') }}: {{ item.quantity }} @ {{ formatPrice(item.unit_price) }}</span>
                    </div>
                  </div>
                </details>
              </td>
              <td class="col-value"><strong>{{ formatMoney(order.total_value) }}</strong></td>
              <td class="col-status">
                <span :class="['badge', getOrderStatusClass(order.status)]">
                  {{ t(`status.${order.status.toLowerCase()}`) }}
                </span>
              </td>
              <td class="col-lead">{{ t('orders.leadTimeDays', { count: order.lead_time_days }) }}</td>
              <td class="col-date">{{ formatDate(order.expected_delivery) }}</td>
            </tr>
          </tbody>
        </table>
      </div>
    </div>

    <div v-if="loading" class="loading">{{ t('common.loading') }}</div>
    <div v-else-if="error" class="error">{{ error }}</div>
    <div v-else>
      <div class="stats-grid">
        <div class="stat-card success">
          <div class="stat-label">{{ t('status.delivered') }}</div>
          <div class="stat-value">{{ getOrdersByStatus('Delivered').length }}</div>
        </div>
        <div class="stat-card info">
          <div class="stat-label">{{ t('status.shipped') }}</div>
          <div class="stat-value">{{ getOrdersByStatus('Shipped').length }}</div>
        </div>
        <div class="stat-card warning">
          <div class="stat-label">{{ t('status.processing') }}</div>
          <div class="stat-value">{{ getOrdersByStatus('Processing').length }}</div>
        </div>
        <div class="stat-card danger">
          <div class="stat-label">{{ t('status.backordered') }}</div>
          <div class="stat-value">{{ getOrdersByStatus('Backordered').length }}</div>
        </div>
      </div>

      <div class="card">
        <div class="card-header">
          <h3 class="card-title">{{ t('orders.allOrders') }} ({{ orders.length }})</h3>
        </div>
        <div class="table-container">
          <table class="orders-table">
            <thead>
              <tr>
                <th class="col-order-number">{{ t('orders.table.orderNumber') }}</th>
                <th class="col-customer">{{ t('orders.table.customer') }}</th>
                <th class="col-items">{{ t('orders.table.items') }}</th>
                <th class="col-status">{{ t('orders.table.status') }}</th>
                <th class="col-date">{{ t('orders.table.orderDate') }}</th>
                <th class="col-date">{{ t('orders.table.expectedDelivery') }}</th>
                <th class="col-value">{{ t('orders.table.totalValue') }}</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="order in orders" :key="order.id">
                <td class="col-order-number"><strong>{{ order.order_number }}</strong></td>
                <td class="col-customer">{{ translateCustomerName(order.customer) }}</td>
                <td class="col-items">
                  <details class="items-details">
                    <summary class="items-summary">
                      {{ t('orders.itemsCount', { count: order.items.length }) }}
                    </summary>
                    <div class="items-dropdown">
                      <div v-for="(item, idx) in order.items" :key="idx" class="item-entry">
                        <span class="item-name">{{ translateProductName(item.name) }}</span>
                        <span class="item-meta">{{ t('orders.quantity') }}: {{ item.quantity }} @ {{ currencySymbol }}{{ item.unit_price }}</span>
                      </div>
                    </div>
                  </details>
                </td>
                <td class="col-status">
                  <span :class="['badge', getOrderStatusClass(order.status)]">
                    {{ t(`status.${order.status.toLowerCase()}`) }}
                  </span>
                </td>
                <td class="col-date">{{ formatDate(order.order_date) }}</td>
                <td class="col-date">{{ formatDate(order.expected_delivery) }}</td>
                <td class="col-value"><strong>{{ currencySymbol }}{{ order.total_value.toLocaleString() }}</strong></td>
              </tr>
            </tbody>
          </table>
        </div>
      </div>
    </div>
  </div>
</template>

<script>
import { ref, onMounted, watch, computed } from 'vue'
import { api } from '../api'
import { useFilters } from '../composables/useFilters'
import { useI18n } from '../composables/useI18n'
import { formatCurrency, formatCurrencyWithDecimals } from '../utils/currency'

export default {
  name: 'Orders',
  setup() {
    const { t, currentCurrency, translateProductName, translateCustomerName } = useI18n()

    const currencySymbol = computed(() => {
      return currentCurrency.value === 'JPY' ? '¥' : '$'
    })
    const loading = ref(true)
    const error = ref(null)
    const orders = ref([])
    const submittedOrders = ref([])
    const submittedLoading = ref(true)
    const submittedError = ref(null)

    // API amounts are USD; these convert to the display currency
    const formatMoney = (usd) => formatCurrency(usd, currentCurrency.value)
    const formatPrice = (usd) => formatCurrencyWithDecimals(usd, currentCurrency.value, 2)

    // Use shared filters
    const {
      selectedPeriod,
      selectedLocation,
      selectedCategory,
      selectedStatus,
      getCurrentFilters
    } = useFilters()

    const loadOrders = async () => {
      try {
        loading.value = true
        const filters = getCurrentFilters()
        const fetchedOrders = await api.getOrders(filters)

        // Restock orders share the /orders list but are shown in "Submitted Orders";
        // exclude them here so they are neither duplicated nor counted as customer orders
        const customerOrders = fetchedOrders.filter(order => order.order_type !== 'restock')

        // Sort orders by order_date (earliest first)
        orders.value = customerOrders.sort((a, b) => {
          const dateA = new Date(a.order_date)
          const dateB = new Date(b.order_date)
          return dateA - dateB
        })
      } catch (err) {
        error.value = 'Failed to load orders: ' + err.message
      } finally {
        loading.value = false
      }
    }

    // Not tied to the global filters and never touches the page-level loading/error state,
    // so a failure here only affects the Submitted Orders card
    const loadSubmittedOrders = async () => {
      try {
        submittedLoading.value = true
        submittedError.value = null
        submittedOrders.value = await api.getRestockOrders()
      } catch (err) {
        submittedError.value = t('orders.submittedOrdersError')
        console.error('Failed to load submitted orders:', err)
      } finally {
        submittedLoading.value = false
      }
    }

    // Watch for filter changes and reload data
    watch([selectedPeriod, selectedLocation, selectedCategory, selectedStatus], () => {
      loadOrders()
    })

    const getOrdersByStatus = (status) => {
      return orders.value.filter(order => order.status === status)
    }

    const getOrderStatusClass = (status) => {
      const statusMap = {
        'Delivered': 'success',
        'Shipped': 'info',
        'Processing': 'warning',
        'Backordered': 'danger'
      }
      return statusMap[status] || 'info'
    }

    const formatDate = (dateString) => {
      const { currentLocale } = useI18n()
      const locale = currentLocale.value === 'ja' ? 'ja-JP' : 'en-US'
      const date = new Date(dateString)
      if (isNaN(date.getTime())) return '-'
      return date.toLocaleDateString(locale, {
        year: 'numeric',
        month: 'short',
        day: 'numeric'
      })
    }

    onMounted(() => {
      loadOrders()
      loadSubmittedOrders()
    })

    return {
      t,
      loading,
      error,
      orders,
      submittedOrders,
      submittedLoading,
      submittedError,
      formatMoney,
      formatPrice,
      getOrdersByStatus,
      getOrderStatusClass,
      formatDate,
      currencySymbol,
      translateProductName,
      translateCustomerName
    }
  }
}
</script>

<style scoped>
/* Fixed layout keeps columns stable; min-width makes the table scroll inside
   .table-container on narrow screens instead of squeezing the columns */
.orders-table {
  table-layout: fixed;
  width: 100%;
  min-width: 64.5rem;
}

.orders-table th,
.orders-table td {
  overflow-wrap: anywhere;
}

/* Column widths (sum = min-width above) */
.col-order-number {
  width: 9.5rem;
  white-space: nowrap;
}

.col-customer {
  width: 10rem;
}

.col-items {
  width: 11rem;
}

.col-status {
  width: 10.5rem; /* fits the longest badge (BACKORDERED) */
}

.col-date {
  width: 8rem;
  white-space: nowrap;
}

.col-value {
  width: 7.5rem;
  text-align: right;
  white-space: nowrap;
}

.col-lead {
  width: 7rem;
  white-space: nowrap;
}

/* "Expected delivery" is wider than its 8rem column and ran into the next header:
   let date headers wrap (cells keep nowrap so dates stay on one line) */
th.col-date {
  white-space: normal;
}

/* Empty state of the "Submitted Orders" card (added with the restocking feature) */
.empty-state {
  text-align: center;
  padding: var(--space-6) var(--space-4);
  color: var(--color-text-muted);
  font-size: 0.938rem;
}

.orders-table td strong {
  color: var(--color-text);
  font-weight: 600;
}

/* Items disclosure */
.items-summary {
  display: inline-flex;
  align-items: center;
  gap: var(--space-2);
  color: var(--color-primary);
  font-weight: 500;
  list-style: none;
  user-select: none;
  cursor: pointer;
  border-radius: var(--radius-sm);
}

.items-summary::-webkit-details-marker {
  display: none;
}

/* CSS triangle instead of a text glyph, rotates when open */
.items-summary::before {
  content: '';
  width: 0;
  height: 0;
  border-style: solid;
  border-width: 4px 0 4px 6px;
  border-color: transparent transparent transparent currentColor;
  transition: transform .2s ease;
}

.items-details[open] .items-summary::before {
  transform: rotate(90deg);
}

.items-summary:hover {
  color: var(--color-primary-hover);
  text-decoration: underline;
}

/* The list expands in the cell flow rather than floating (position: absolute):
   .table-container has overflow-x: auto, which also clips vertically, so a
   floating panel on the last rows would be cut off or add a scrollbar */
.items-dropdown {
  margin-top: var(--space-2);
  padding: var(--space-2);
  background: var(--color-bg);
  border: 1px solid var(--color-border);
  border-radius: var(--radius-md);
}

.item-entry {
  display: flex;
  flex-direction: column;
  gap: var(--space-1);
  padding: var(--space-2);
  border-bottom: 1px solid var(--color-border);
}

.item-entry:last-child {
  border-bottom: none;
}

.item-name {
  font-size: .875rem;
  font-weight: 500;
  color: var(--color-text);
}

.item-meta {
  font-size: .813rem;
  color: var(--color-text-muted);
}
</style>
