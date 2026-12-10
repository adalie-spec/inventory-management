<template>
  <div class="app">
    <a href="#main-content" class="skip-link">{{ t('nav.skipToContent') }}</a>

    <aside id="app-sidebar" ref="sidebarEl" class="sidebar" :class="{ 'is-open': menuOpen }">
      <div class="sidebar-brand">
        <div class="brand-text">
          <div class="brand-name">{{ t('nav.companyName') }}</div>
          <div class="brand-subtitle">{{ t('nav.subtitle') }}</div>
        </div>
        <!-- Only shown in the mobile drawer, where the top bar button is covered by the drawer -->
        <button
          type="button"
          class="sidebar-close"
          :aria-label="t('nav.closeMenu')"
          @click="closeMenu(true)"
        >
          <svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
            <path d="M18 6 6 18" />
            <path d="m6 6 12 12" />
          </svg>
        </button>
      </div>

      <nav class="sidebar-nav" :aria-label="t('nav.mainNavigation')">
        <router-link
          v-for="item in navItems"
          :key="item.to"
          :to="item.to"
          class="sidebar-link"
        >
          <svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
            <path v-for="d in item.icon" :key="d" :d="d" />
          </svg>
          <span>{{ t(item.label) }}</span>
        </router-link>
      </nav>

      <div class="sidebar-footer">
        <LanguageSwitcher />
        <ProfileMenu
          @show-profile-details="showProfileDetails = true"
          @show-tasks="showTasks = true"
        />
      </div>
    </aside>

    <div
      class="sidebar-backdrop"
      :class="{ 'is-visible': menuOpen }"
      aria-hidden="true"
      @click="closeMenu()"
    ></div>

    <!-- inert while the mobile drawer is open: keeps Tab and screen-reader focus inside the drawer
         (the backdrop and the drawer are siblings of this column, so they stay interactive) -->
    <div class="app-column" :inert="menuOpen">
      <div class="mobile-topbar">
        <button
          ref="menuButtonEl"
          type="button"
          class="menu-button"
          aria-controls="app-sidebar"
          :aria-expanded="menuOpen ? 'true' : 'false'"
          :aria-label="menuOpen ? t('nav.closeMenu') : t('nav.openMenu')"
          @click="toggleMenu"
        >
          <svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
            <path d="M4 6h16" />
            <path d="M4 12h16" />
            <path d="M4 18h16" />
          </svg>
        </button>
        <span class="mobile-topbar-title">{{ t('nav.companyName') }}</span>
      </div>

      <!-- Hidden on routes whose data ignores the global filters (route meta.hideFilters) -->
      <FilterBar v-if="showFilters" />

      <!-- tabindex="-1" lets the skip link move focus here in every browser -->
      <main id="main-content" class="main-content" tabindex="-1">
        <router-view />
      </main>
    </div>

    <ProfileDetailsModal
      :is-open="showProfileDetails"
      @close="showProfileDetails = false"
    />

    <TasksModal
      :is-open="showTasks"
      :tasks="tasks"
      @close="showTasks = false"
      @add-task="addTask"
      @delete-task="deleteTask"
      @toggle-task="toggleTask"
    />
  </div>
</template>

<script>
import { ref, onMounted, onBeforeUnmount, computed, watch, nextTick } from 'vue'
import { useRoute } from 'vue-router'
import { api } from './api'
import { useAuth } from './composables/useAuth'
import { useI18n } from './composables/useI18n'
import FilterBar from './components/FilterBar.vue'
import ProfileMenu from './components/ProfileMenu.vue'
import ProfileDetailsModal from './components/ProfileDetailsModal.vue'
import TasksModal from './components/TasksModal.vue'
import LanguageSwitcher from './components/LanguageSwitcher.vue'

// Sidebar entries: route, i18n key and stroke icon paths (24x24 grid, Lucide-style)
const navItems = [
  {
    to: '/',
    label: 'nav.overview',
    icon: ['M3 3h7v9H3z', 'M14 3h7v5h-7z', 'M14 12h7v9h-7z', 'M3 16h7v5H3z']
  },
  {
    to: '/inventory',
    label: 'nav.inventory',
    icon: [
      'M21 8a2 2 0 0 0-1-1.73l-7-4a2 2 0 0 0-2 0l-7 4A2 2 0 0 0 3 8v8a2 2 0 0 0 1 1.73l7 4a2 2 0 0 0 2 0l7-4A2 2 0 0 0 21 16z',
      'm3.3 7 8.7 5 8.7-5',
      'M12 22V12'
    ]
  },
  {
    to: '/orders',
    label: 'nav.orders',
    icon: [
      'M8 6h13',
      'M8 12h13',
      'M8 18h13',
      'M3 6h.01',
      'M3 12h.01',
      'M3 18h.01'
    ]
  },
  {
    to: '/spending',
    label: 'nav.finance',
    icon: [
      'M19 7V5a2 2 0 0 0-2-2H5a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2v-2',
      'M21 12v4h-4a2 2 0 0 1 0-4z'
    ]
  },
  {
    to: '/demand',
    label: 'nav.demandForecast',
    icon: ['M22 7 13.5 15.5l-5-5L2 17', 'M16 7h6v6']
  },
  {
    to: '/restocking',
    label: 'nav.restocking',
    icon: [
      'M3 12a9 9 0 0 1 9-9 9.75 9.75 0 0 1 6.74 2.74L21 8',
      'M21 3v5h-5',
      'M21 12a9 9 0 0 1-9 9 9.75 9.75 0 0 1-6.74-2.74L3 16',
      'M8 16H3v5'
    ]
  },
  {
    to: '/reports',
    label: 'nav.reports',
    icon: [
      'M15 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V7z',
      'M14 2v4a2 2 0 0 0 2 2h4',
      'M8 13h8',
      'M8 17h8'
    ]
  }
]

export default {
  name: 'App',
  components: {
    FilterBar,
    ProfileMenu,
    ProfileDetailsModal,
    TasksModal,
    LanguageSwitcher
  },
  setup() {
    const { currentUser } = useAuth()
    const { t } = useI18n()
    const route = useRoute()
    const showProfileDetails = ref(false)
    const showTasks = ref(false)
    const apiTasks = ref([])

    // Mobile drawer state (the sidebar is always visible on desktop)
    const menuOpen = ref(false)
    const sidebarEl = ref(null)
    const menuButtonEl = ref(null)

    // Merge mock tasks from currentUser with API tasks
    const tasks = computed(() => {
      return [...currentUser.value.tasks, ...apiTasks.value]
    })

    const closeMenu = (restoreFocus = false) => {
      menuOpen.value = false
      if (restoreFocus) {
        // The drawer hides its content (visibility), so focus must go back to a visible control
        nextTick(() => menuButtonEl.value?.focus())
      }
    }

    const toggleMenu = async () => {
      menuOpen.value = !menuOpen.value
      if (menuOpen.value) {
        // Move focus into the drawer so keyboard users land on the navigation
        await nextTick()
        sidebarEl.value?.querySelector('.sidebar-link')?.focus()
      }
    }

    const onKeydown = (event) => {
      if (event.key === 'Escape' && menuOpen.value) {
        closeMenu(true)
      }
    }

    // Navigating from the drawer closes it
    watch(() => route.fullPath, () => closeMenu())

    const showFilters = computed(() => !route.meta.hideFilters)

    // The drawer only exists below 768px. If the window grows past it while the drawer is open,
    // close it: otherwise the page would stay inert (see :inert on .app-column) with no drawer shown.
    const desktopQuery = window.matchMedia('(min-width: 768px)')
    const onDesktopChange = (event) => {
      if (event.matches) closeMenu()
    }

    onMounted(() => {
      document.addEventListener('keydown', onKeydown)
      desktopQuery.addEventListener('change', onDesktopChange)
    })
    onBeforeUnmount(() => {
      document.removeEventListener('keydown', onKeydown)
      desktopQuery.removeEventListener('change', onDesktopChange)
    })

    const loadTasks = async () => {
      try {
        apiTasks.value = await api.getTasks()
      } catch (err) {
        console.error('Failed to load tasks:', err)
      }
    }

    const addTask = async (taskData) => {
      try {
        const newTask = await api.createTask(taskData)
        // Add new task to the beginning of the array
        apiTasks.value.unshift(newTask)
      } catch (err) {
        console.error('Failed to add task:', err)
      }
    }

    const deleteTask = async (taskId) => {
      try {
        // Check if it's a mock task (from currentUser)
        const isMockTask = currentUser.value.tasks.some(t => t.id === taskId)

        if (isMockTask) {
          // Remove from mock tasks
          const index = currentUser.value.tasks.findIndex(t => t.id === taskId)
          if (index !== -1) {
            currentUser.value.tasks.splice(index, 1)
          }
        } else {
          // Remove from API tasks
          await api.deleteTask(taskId)
          apiTasks.value = apiTasks.value.filter(t => t.id !== taskId)
        }
      } catch (err) {
        console.error('Failed to delete task:', err)
      }
    }

    const toggleTask = async (taskId) => {
      try {
        // Check if it's a mock task (from currentUser)
        const mockTask = currentUser.value.tasks.find(t => t.id === taskId)

        if (mockTask) {
          // Toggle mock task status
          mockTask.status = mockTask.status === 'pending' ? 'completed' : 'pending'
        } else {
          // Toggle API task
          const updatedTask = await api.toggleTask(taskId)
          const index = apiTasks.value.findIndex(t => t.id === taskId)
          if (index !== -1) {
            apiTasks.value[index] = updatedTask
          }
        }
      } catch (err) {
        console.error('Failed to toggle task:', err)
      }
    }

    onMounted(loadTasks)

    return {
      t,
      navItems,
      menuOpen,
      showFilters,
      sidebarEl,
      menuButtonEl,
      closeMenu,
      toggleMenu,
      showProfileDetails,
      showTasks,
      tasks,
      addTask,
      deleteTask,
      toggleTask
    }
  }
}
</script>

<style>
/* ==========================================================================
   Design tokens
   ========================================================================== */
:root {
  /* Spacing (4px base) */
  --space-1: .25rem;
  --space-2: .5rem;
  --space-3: .75rem;
  --space-4: 1rem;
  --space-5: 1.5rem;
  --space-6: 2rem;
  --space-8: 3rem;

  /* Radius */
  --radius-sm: 6px;
  --radius-md: 8px;
  --radius-lg: 12px;
  --radius-full: 9999px;

  /* Neutral palette (slate) */
  --color-bg: #f8fafc;
  --color-surface: #ffffff;
  --color-surface-muted: #f1f5f9;
  --color-border: #e2e8f0;
  --color-border-strong: #cbd5e1;
  --color-text: #0f172a;
  --color-text-secondary: #475569;
  --color-text-muted: #64748b;

  /* Accent (single) */
  --color-primary: #2563eb;
  --color-primary-hover: #1d4ed8;
  --color-primary-soft: #eff6ff;

  /* Status colors: solid (text/icons/values) + soft background + readable text on soft */
  --color-success: #059669;
  --color-success-soft: #d1fae5;
  --color-success-text: #065f46;
  --color-warning: #ea580c;
  --color-warning-soft: #fed7aa;
  --color-warning-text: #92400e;
  --color-danger: #dc2626;
  --color-danger-soft: #fecaca;
  --color-danger-text: #991b1b;
  --color-danger-bg: #fef2f2;
  --color-info: #2563eb;
  --color-info-soft: #dbeafe;
  --color-info-text: #1e40af;
  --color-neutral-soft: #e0e7ff;
  --color-neutral-text: #3730a3;

  /* Elevation */
  --shadow-sm: 0 1px 2px rgba(15, 23, 42, .06);
  --shadow-md: 0 4px 12px rgba(15, 23, 42, .08);

  /* Layout */
  --sidebar-width: 16rem;
  --content-max: 100rem;
  --topbar-height: 3.5rem;
  --page-padding: var(--space-6);

  /* Focus rings: #2563eb on light surfaces, #93c5fd on the dark sidebar */
  --focus-ring: #2563eb;
  --focus-ring-on-dark: #93c5fd;

  /* Dark sidebar. Contrast on --sidebar-bg (#0f172a):
     --sidebar-text #cbd5e1 12.0:1, --sidebar-text-muted #94a3b8 6.9:1,
     --sidebar-text-strong #f8fafc 17.1:1; --sidebar-active-text #fff on #1e3a8a 10.4:1 */
  --sidebar-bg: #0f172a;
  --sidebar-border: #1e293b;
  --sidebar-text: #cbd5e1;
  --sidebar-text-muted: #94a3b8;
  --sidebar-text-strong: #f8fafc;
  --sidebar-hover: #1e293b;
  --sidebar-active-bg: #1e3a8a;
  --sidebar-active-text: #ffffff;
}

@media (max-width: 767.98px) {
  :root {
    --page-padding: var(--space-4);
  }
}

/* ==========================================================================
   Base
   ========================================================================== */
* {
  margin: 0;
  padding: 0;
  box-sizing: border-box;
}

body {
  font-family: 'Inter', -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, Oxygen, Ubuntu, Cantarell, sans-serif;
  background: var(--color-bg);
  color: var(--color-text);
  -webkit-font-smoothing: antialiased;
  -moz-osx-font-smoothing: grayscale;
}

:focus-visible {
  outline: 2px solid var(--focus-ring);
  outline-offset: 2px;
}

@media (prefers-reduced-motion: reduce) {
  *,
  *::before,
  *::after {
    transition-duration: .01ms !important;
    animation-duration: .01ms !important;
    animation-iteration-count: 1 !important;
    scroll-behavior: auto !important;
  }
}

/* ==========================================================================
   App shell: sidebar | column (mobile top bar, filter bar, main)
   ========================================================================== */
.app {
  display: grid;
  grid-template-columns: var(--sidebar-width) minmax(0, 1fr);
  min-height: 100vh;
  min-height: 100dvh;
}

.app-column {
  display: flex;
  flex-direction: column;
  min-width: 0; /* lets wide tables scroll inside the column instead of stretching the grid */
  min-height: 100vh;
  min-height: 100dvh;
}

.skip-link {
  position: fixed;
  top: var(--space-2);
  left: var(--space-2);
  z-index: 400;
  padding: var(--space-3) var(--space-4);
  background: var(--color-primary);
  color: #ffffff;
  font-weight: 600;
  font-size: .875rem;
  text-decoration: none;
  border-radius: var(--radius-md);
  box-shadow: var(--shadow-md);
  transform: translateY(-200%);
}

.skip-link:focus {
  transform: translateY(0);
  outline: 2px solid #ffffff;
  outline-offset: 2px;
}

/* ---- Sidebar ---- */
.sidebar {
  position: sticky;
  top: 0;
  align-self: start;
  height: 100vh;
  height: 100dvh;
  display: flex;
  flex-direction: column;
  overflow-y: auto;
  background: var(--sidebar-bg);
  border-right: 1px solid var(--sidebar-border);
  color: var(--sidebar-text);
  z-index: 200;
}

.sidebar :focus-visible {
  outline-color: var(--focus-ring-on-dark);
}

.sidebar-brand {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: var(--space-2);
  padding: var(--space-5) var(--space-4);
  border-bottom: 1px solid var(--sidebar-border);
}

.brand-name {
  font-size: 1.125rem;
  font-weight: 700;
  line-height: 1.3;
  color: var(--sidebar-text-strong);
  letter-spacing: -0.025em;
}

.brand-subtitle {
  margin-top: var(--space-1);
  font-size: .75rem;
  line-height: 1.4;
  color: var(--sidebar-text-muted);
}

.sidebar-close {
  display: none;
}

.sidebar-nav {
  flex: 1;
  display: flex;
  flex-direction: column;
  gap: var(--space-1);
  padding: var(--space-4) var(--space-3);
}

.sidebar-link {
  display: flex;
  align-items: center;
  gap: var(--space-3);
  min-height: 2.5rem;
  padding: var(--space-2) var(--space-3);
  border-radius: var(--radius-md);
  color: var(--sidebar-text);
  font-size: .938rem;
  font-weight: 500;
  text-decoration: none;
  transition: background-color .15s ease, color .15s ease;
}

.sidebar-link svg {
  flex-shrink: 0;
}

.sidebar-link:hover {
  background: var(--sidebar-hover);
  color: var(--sidebar-text-strong);
}

/* Vue Router sets this class (and aria-current="page") on the exact match */
.sidebar-link.router-link-exact-active {
  background: var(--sidebar-active-bg);
  color: var(--sidebar-active-text);
  font-weight: 600;
}

.sidebar-footer {
  display: flex;
  flex-direction: column;
  gap: var(--space-2);
  padding: var(--space-3);
  border-top: 1px solid var(--sidebar-border);
}

.sidebar-backdrop {
  display: none;
}

/* ---- Mobile top bar (hidden on desktop) ---- */
.mobile-topbar {
  display: none;
}

/* ---- Main ---- */
.main-content {
  flex: 1;
  width: 100%;
  max-width: var(--content-max);
  margin: 0 auto;
  padding: var(--space-6) var(--page-padding);
  background: var(--color-bg);
}

.main-content:focus {
  outline: none; /* programmatic focus target only (skip link) */
}

/* Below 768px the sidebar becomes an off-canvas drawer */
@media (max-width: 767.98px) {
  .app {
    display: block;
  }

  .sidebar {
    position: fixed;
    top: 0;
    bottom: 0;
    left: 0;
    width: min(var(--sidebar-width), 85vw);
    height: auto;
    transform: translateX(-100%);
    /* visibility hides the closed drawer from keyboard and screen readers; it flips
       after the slide-out finishes (delay) and immediately when opening */
    visibility: hidden;
    transition: transform .25s ease, visibility 0s linear .25s;
  }

  .sidebar.is-open {
    transform: translateX(0);
    visibility: visible;
    transition-delay: 0s;
    box-shadow: var(--shadow-md);
  }

  .sidebar-close {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    flex-shrink: 0;
    width: 2.5rem;
    height: 2.5rem;
    margin: calc(var(--space-2) * -1) calc(var(--space-2) * -1) 0 0;
    background: transparent;
    border: 0;
    border-radius: var(--radius-md);
    color: var(--sidebar-text);
    cursor: pointer;
  }

  .sidebar-close:hover {
    background: var(--sidebar-hover);
    color: var(--sidebar-text-strong);
  }

  .sidebar-link {
    min-height: 2.75rem;
  }

  .sidebar-backdrop {
    display: block;
    position: fixed;
    inset: 0;
    z-index: 190;
    background: rgba(15, 23, 42, .5);
    opacity: 0;
    pointer-events: none;
    transition: opacity .25s ease;
  }

  .sidebar-backdrop.is-visible {
    opacity: 1;
    pointer-events: auto;
  }

  .mobile-topbar {
    display: flex;
    align-items: center;
    gap: var(--space-3);
    position: sticky;
    top: 0;
    z-index: 100;
    height: var(--topbar-height);
    padding: 0 var(--space-3);
    background: var(--sidebar-bg);
    color: var(--sidebar-text-strong);
    border-bottom: 1px solid var(--sidebar-border);
  }

  .mobile-topbar :focus-visible {
    outline-color: var(--focus-ring-on-dark);
  }

  .menu-button {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    width: 2.5rem;
    height: 2.5rem;
    background: transparent;
    border: 0;
    border-radius: var(--radius-md);
    color: var(--sidebar-text-strong);
    cursor: pointer;
  }

  .menu-button:hover {
    background: var(--sidebar-hover);
  }

  .mobile-topbar-title {
    font-size: 1rem;
    font-weight: 700;
    letter-spacing: -0.025em;
  }
}

/* ==========================================================================
   Shared components (class names used by the views)
   ========================================================================== */

/* Page header. Expected markup:
   <div class="page-header">
     <div class="page-header-text"><h2>Title</h2><p>One-line description</p></div>
     <div class="page-header-actions"> optional buttons/controls </div>
   </div>
   Legacy markup (h2 + p as direct children, no wrapper) still renders correctly. */
.page-header {
  display: grid;
  grid-template-columns: minmax(0, 1fr) auto;
  column-gap: var(--space-4);
  align-items: start;
  margin-bottom: var(--space-5);
}

.page-header > :not(.page-header-actions) {
  grid-column: 1;
}

.page-header h1,
.page-header h2 {
  font-size: 1.5rem;
  line-height: 1.25;
  font-weight: 700;
  color: var(--color-text);
  letter-spacing: -0.025em;
  margin-bottom: var(--space-1);
}

.page-header p {
  color: var(--color-text-muted);
  font-size: .938rem;
  line-height: 1.5;
}

.page-header-actions {
  grid-column: 2;
  grid-row: 1 / span 2; /* spans title + description when they are direct children */
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: flex-end;
  gap: var(--space-2);
}

@media (max-width: 767.98px) {
  .page-header {
    grid-template-columns: minmax(0, 1fr);
    row-gap: var(--space-3);
  }

  .page-header-actions {
    grid-column: 1;
    grid-row: auto;
    justify-content: flex-start;
  }
}

/* Stats */
.stats-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(min(100%, 15rem), 1fr));
  gap: var(--space-5);
  margin-bottom: var(--space-5);
}

.stat-card {
  background: var(--color-surface);
  padding: var(--space-5);
  border-radius: var(--radius-lg);
  border: 1px solid var(--color-border);
  box-shadow: var(--shadow-sm);
  transition: border-color .15s ease, box-shadow .15s ease;
}

.stat-card:hover {
  border-color: var(--color-border-strong);
  box-shadow: var(--shadow-md);
}

.stat-label {
  color: var(--color-text-muted);
  font-size: .75rem;
  font-weight: 600;
  text-transform: uppercase;
  letter-spacing: .05em;
  margin-bottom: var(--space-2);
}

.stat-value {
  font-size: 2rem;
  line-height: 1.2;
  font-weight: 700;
  color: var(--color-text);
  letter-spacing: -0.025em;
}

.stat-card.warning .stat-value {
  color: var(--color-warning);
}

.stat-card.success .stat-value {
  color: var(--color-success);
}

.stat-card.danger .stat-value {
  color: var(--color-danger);
}

.stat-card.info .stat-value {
  color: var(--color-info);
}

/* Cards */
.card {
  background: var(--color-surface);
  border-radius: var(--radius-lg);
  padding: var(--space-5);
  border: 1px solid var(--color-border);
  box-shadow: var(--shadow-sm);
  margin-bottom: var(--space-5);
}

/* Opt-in for cards/stat cards that are clickable (add to the element with the handler) */
.card-interactive {
  cursor: pointer;
  transition: border-color .15s ease, box-shadow .15s ease;
}

.card-interactive:hover {
  border-color: var(--color-border-strong);
  box-shadow: var(--shadow-md);
}

.card-header {
  display: flex;
  flex-wrap: wrap;
  justify-content: space-between;
  align-items: center;
  gap: var(--space-3);
  margin-bottom: var(--space-4);
  padding-bottom: var(--space-3);
  border-bottom: 1px solid var(--color-border);
}

.card-title {
  font-size: 1.063rem;
  font-weight: 700;
  color: var(--color-text);
  letter-spacing: -0.025em;
}

/* Tables */
.table-container {
  overflow-x: auto;
  max-width: 100%;
}

table {
  width: 100%;
  border-collapse: collapse;
}

thead {
  background: var(--color-bg);
  border-top: 1px solid var(--color-border);
  border-bottom: 1px solid var(--color-border);
}

th {
  text-align: left;
  padding: var(--space-3) var(--space-4);
  font-weight: 600;
  color: var(--color-text-secondary);
  font-size: .75rem;
  text-transform: uppercase;
  letter-spacing: .05em;
}

td {
  padding: var(--space-3) var(--space-4);
  border-top: 1px solid var(--color-surface-muted);
  color: var(--color-text-secondary);
  font-size: .875rem;
}

tbody tr {
  transition: background-color .15s ease;
}

tbody tr:hover {
  background: var(--color-bg);
}

/* Badges */
.badge {
  display: inline-flex;
  align-items: center;
  padding: var(--space-1) var(--space-3);
  border-radius: var(--radius-full);
  font-size: .75rem;
  font-weight: 600;
  line-height: 1.25;
  text-transform: uppercase;
  letter-spacing: .025em;
  white-space: nowrap;
}

.badge.success,
.badge.increasing {
  background: var(--color-success-soft);
  color: var(--color-success-text);
}

.badge.warning,
.badge.medium {
  background: var(--color-warning-soft);
  color: var(--color-warning-text);
}

.badge.danger,
.badge.decreasing,
.badge.high {
  background: var(--color-danger-soft);
  color: var(--color-danger-text);
}

.badge.info,
.badge.low {
  background: var(--color-info-soft);
  color: var(--color-info-text);
}

.badge.stable {
  background: var(--color-neutral-soft);
  color: var(--color-neutral-text);
}

/* States */
.loading {
  text-align: center;
  padding: var(--space-8);
  color: var(--color-text-muted);
  font-size: .938rem;
}

.error {
  background: var(--color-danger-bg);
  border: 1px solid var(--color-danger-soft);
  color: var(--color-danger-text);
  padding: var(--space-4);
  border-radius: var(--radius-md);
  margin: var(--space-4) 0;
  font-size: .938rem;
}
</style>
