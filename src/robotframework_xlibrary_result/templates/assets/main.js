
            function scrollToStep(stepId) {
                const target = document.getElementById(stepId);
                if (target) {
                    const headerOffset = 100;
                    const elementPosition = target.getBoundingClientRect().top + window.pageYOffset;
                    const offsetPosition = elementPosition - headerOffset;
                    window.scrollTo({ top: offsetPosition, behavior: 'smooth' });
                }
            }

            function toggleAccordion(btn) {
                const content = btn.nextElementSibling;
                const icon = btn.querySelector('.tw-accordion-icon');
                icon.classList.toggle('rotate-180');
                if (content.style.maxHeight) {
                    content.style.maxHeight = null;
                    content.style.padding = "0";
                    content.classList.add('opacity-0');
                } else {
                    content.style.maxHeight = content.scrollHeight + "px";
                    content.style.padding = "1rem";
                    content.classList.remove('opacity-0');
                }
            }

            function toggleStep(collapseId) {
                const content = document.getElementById(collapseId);
                const icon = document.getElementById('icon-' + collapseId);
                if (content && icon) {
                    if (content.style.maxHeight && content.style.maxHeight !== '0px') {
                        content.style.maxHeight = '0px';
                        icon.style.transform = 'rotate(0deg)';
                    } else {
                        content.style.maxHeight = content.scrollHeight + 'px';
                        icon.style.transform = 'rotate(180deg)';
                    }
                }
            }

            function expandAllSteps() {
                document.querySelectorAll('.step-content').forEach(c => { c.style.maxHeight = c.scrollHeight + 'px'; });
                document.querySelectorAll('[id^="icon-collapse-"]').forEach(i => { i.style.transform = 'rotate(180deg)'; });
            }

            function collapseAllSteps() {
                document.querySelectorAll('.step-content').forEach(c => { c.style.maxHeight = '0px'; });
                document.querySelectorAll('[id^="icon-collapse-"]').forEach(i => { i.style.transform = 'rotate(0deg)'; });
            }

            function showTestCaseTab(tc_id) {
                document.querySelectorAll('.test-case-tab-content').forEach(t => t.classList.add('hidden'));
                document.querySelectorAll('.test-case-tab-button').forEach(b => {
                    b.classList.remove('text-gray-900', 'border-gray-900');
                    b.classList.add('text-gray-600', 'border-transparent');
                });
                const targetTab = document.getElementById('tab-' + tc_id);
                if (targetTab) targetTab.classList.remove('hidden');
                const targetBtn = document.getElementById('btn-tab-' + tc_id);
                if (targetBtn) {
                    targetBtn.classList.remove('text-gray-600', 'border-transparent');
                    targetBtn.classList.add('text-gray-900', 'border-gray-900');
                }
            }

            function showConfigTab(tabName) {
                document.querySelectorAll('.config-tab-content').forEach(c => c.classList.add('hidden'));
                document.querySelectorAll('.config-tab-button').forEach(b => {
                    b.classList.remove('text-gray-900', 'border-gray-900');
                    b.classList.add('text-gray-600', 'border-transparent');
                });
                const targetContent = document.getElementById('config-tab-' + tabName);
                if (targetContent) targetContent.classList.remove('hidden');
                const targetBtn = document.getElementById('btn-config-tab-' + tabName);
                if (targetBtn) {
                    targetBtn.classList.remove('text-gray-600', 'border-transparent');
                    targetBtn.classList.add('text-gray-900', 'border-gray-900');
                }
            }

            document.addEventListener('DOMContentLoaded', () => {
                const scrollToResultsButton = document.getElementById('scrollToResults');
                if (scrollToResultsButton) {
                    scrollToResultsButton.addEventListener("click", () => {
                        const targetElement = document.querySelector("#executionResultsTable");
                        if (targetElement) targetElement.scrollIntoView({ behavior: "smooth", block: "start" });
                    });
                    window.addEventListener("scroll", () => {
                        if (window.scrollY > 300) {
                            scrollToResultsButton.classList.remove('hidden');
                        } else {
                            scrollToResultsButton.classList.add('hidden');
                        }
                    });
                }

                const table = document.getElementById('executionResultsTable');
                const paginationControls = document.getElementById('paginationControls');
                const searchInput = document.getElementById('searchInput');
                let currentPage = 1;
                const rowsPerPage = 5;
                let allRows = [];
                let visibleRows = [];

                function filterRows() {
                    if (!table) return;
                    let filter = searchInput ? searchInput.value.toLowerCase() : '';
                    allRows = Array.from(table.querySelectorAll('tbody tr'));
                    visibleRows = allRows.filter(tr => {
                        return (
                            tr.cells[0].innerText.toLowerCase().includes(filter) ||
                            tr.cells[1].innerText.toLowerCase().includes(filter) ||
                            tr.cells[2].innerText.toLowerCase().includes(filter) ||
                            tr.cells[3].innerText.toLowerCase().includes(filter) ||
                            tr.cells[4].innerText.toLowerCase().includes(filter)
                        );
                    });
                    allRows.forEach(tr => tr.classList.add('hidden'));
                    currentPage = 1;
                    displayRows();
                }

                function displayRows() {
                    if (!table) return;
                    if (visibleRows.length === 0) { paginationControls.innerHTML = ''; return; }
                    visibleRows.forEach(tr => tr.classList.add('hidden'));
                    const start = (currentPage - 1) * rowsPerPage;
                    visibleRows.slice(start, start + rowsPerPage).forEach(tr => tr.classList.remove('hidden'));
                    updatePaginationControls(visibleRows.length);
                }

                function updatePaginationControls(totalRows) {
                    if (!paginationControls) return;
                    paginationControls.innerHTML = '';
                    const totalPages = Math.ceil(totalRows / rowsPerPage);
                    for (let i = 1; i <= totalPages; i++) {
                        const btn = document.createElement('button');
                        btn.className = 'px-3 py-1 text-sm font-medium rounded-md border transition-colors ' +
                            (i === currentPage ? 'bg-gray-900 text-white border-gray-900' : 'bg-white text-gray-700 border-gray-300 hover:bg-gray-50');
                        btn.textContent = i;
                        btn.addEventListener('click', () => { currentPage = i; displayRows(); });
                        paginationControls.appendChild(btn);
                    }
                }

                if (searchInput) searchInput.addEventListener('keyup', filterRows);
                if (table) filterRows();

                const firstTabBtn = document.querySelector('.test-case-tab-button');
                if (firstTabBtn) firstTabBtn.click();
            });
