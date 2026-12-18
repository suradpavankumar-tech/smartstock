import React, { useState, useEffect, useMemo } from "react";
import {
  Package,
  Plus,
  Upload,
  Search,
  AlertTriangle,
  Archive,
  CheckCircle2,
  RefreshCw,
  Pencil,
  Tag,
  X,
  FolderPlus,
  Download,
  Camera,
  AlertCircle,
  Layers,
  ShieldCheck,
  Filter,
} from "lucide-react";
import { api } from "../services/api";
import {
  Category,
  CsvImportExecuteResult,
  CsvImportPreviewResult,
  Product,
} from "../types";
import { useLanguage } from "../context/LanguageContext";
import { BarcodeStickerModal } from "../components/BarcodeStickerModal";
import { CameraBarcodeScannerModal } from "../components/common/CameraBarcodeScannerModal";
import { KannadaText } from "../components/common/KannadaText";
import { getErrorMessage } from "../utils/errors";
import { ProductCreateModal } from "../features/products/ProductCreateModal";
import { ProductEditModal } from "../features/products/ProductEditModal";
import { ProductCsvImportModal } from "../features/products/ProductCsvImportModal";
import { CategoryFormModal } from "../features/products/CategoryFormModal";
import { ArchiveConfirmModal, ArchiveTarget } from "../features/products/ArchiveConfirmModal";

type ViewTab = "CATALOGUE" | "CATEGORIES";
type StockStatusTab = "ALL" | "IN_STOCK" | "LOW_STOCK" | "OUT_OF_STOCK";

const toLocalISODate = (dateObj: Date): string => {
  const y = dateObj.getFullYear();
  const m = String(dateObj.getMonth() + 1).padStart(2, "0");
  const d = String(dateObj.getDate()).padStart(2, "0");
  return `${y}-${m}-${d}`;
};

const SPECTRUM_DOT_STYLES = [
  "bg-[#5EEAD4]",
  "bg-[#7DD3FC]",
  "bg-[#A78BFA]",
  "bg-[#6EE7B7]",
  "bg-[#FBBF24]",
];

interface ProductsPageProps {
  initialTab?: ViewTab;
}

export const ProductsPage: React.FC<ProductsPageProps> = ({ initialTab = "CATALOGUE" }) => {
  const { t, language, formatMoney, tData } = useLanguage();
  const isKn = language === "kn";

  const [products, setProducts] = useState<Product[]>([]);
  const [categories, setCategories] = useState<Category[]>([]);
  const [loading, setLoading] = useState<boolean>(true);
  const [pageError, setPageError] = useState<string | null>(null);

  const [activeTab, setActiveTab] = useState<ViewTab>(initialTab);
  useEffect(() => {
    setActiveTab(initialTab);
  }, [initialTab]);
  const [search, setSearch] = useState("");
  const [debouncedSearch, setDebouncedSearch] = useState("");
  const [selectedCategory, setSelectedCategory] = useState<number | undefined>();
  const [stockFilter, setStockFilter] = useState<StockStatusTab>("ALL");
  const [showCameraScanner, setShowCameraScanner] = useState(false);

  // Create Product Modal State
  const [isCreateModalOpen, setIsCreateModalOpen] = useState(false);
  const [newProdName, setNewProdName] = useState("");
  const [newProdSku, setNewProdSku] = useState("");
  const [newProdBarcode, setNewProdBarcode] = useState("");
  const [newProdCategory, setNewProdCategory] = useState<number | undefined>();
  const [newProdUnit, setNewProdUnit] = useState("piece");
  const [newProdCost, setNewProdCost] = useState<string>("0");
  const [newProdPrice, setNewProdPrice] = useState<string>("");
  const [newProdStock, setNewProdStock] = useState<string>("0");
  const [newProdThreshold, setNewProdThreshold] = useState<string>("10");
  const [newProdTax, setNewProdTax] = useState<number>(0);
  const [createSubmitting, setCreateSubmitting] = useState(false);
  const [modalError, setModalError] = useState<string | null>(null);

  // Edit Product Modal State
  const [isEditModalOpen, setIsEditModalOpen] = useState(false);
  const [editingProduct, setEditingProduct] = useState<Product | null>(null);
  const [editProdName, setEditProdName] = useState("");
  const [editProdSku, setEditProdSku] = useState("");
  const [editProdBarcode, setEditProdBarcode] = useState("");
  const [editProdCategory, setEditProdCategory] = useState<number | undefined>();
  const [editProdUnit, setEditProdUnit] = useState("piece");
  const [editProdCost, setEditProdCost] = useState<string>("0");
  const [editProdPrice, setEditProdPrice] = useState<string>("0");
  const [editProdThreshold, setEditProdThreshold] = useState<string>("10");
  const [editProdTax, setEditProdTax] = useState<number>(0);
  const [editSubmitting, setEditSubmitting] = useState(false);
  const [editModalError, setEditModalError] = useState<string | null>(null);

  // Create / Edit Category Modal State
  const [isCategoryModalOpen, setIsCategoryModalOpen] = useState(false);
  const [editingCategory, setEditingCategory] = useState<Category | null>(null);
  const [catName, setCatName] = useState("");
  const [catSection, setCatSection] = useState("Aisle 1");
  const [catDesc, setCatDesc] = useState("");
  const [catModalSubmitting, setCatModalSubmitting] = useState(false);
  const [catModalError, setCatModalError] = useState<string | null>(null);

  // CSV Import State
  const [isImportModalOpen, setIsImportModalOpen] = useState(false);
  const [importFile, setImportFile] = useState<File | null>(null);
  const [previewResult, setPreviewResult] = useState<CsvImportPreviewResult | null>(null);
  const [importing, setImporting] = useState(false);
  const [importError, setImportError] = useState<string | null>(null);
  const [importSuccessResult, setImportSuccessResult] = useState<CsvImportExecuteResult | null>(null);
  const [isExporting, setIsExporting] = useState(false);

  // Archive Confirm Modal State (replaces native confirm/alert)
  const [archiveTarget, setArchiveTarget] = useState<ArchiveTarget | null>(null);
  const [archiving, setArchiving] = useState(false);
  const [archiveError, setArchiveError] = useState<string | null>(null);

  // Barcode Label Modal State
  const [selectedProductForStickers, setSelectedProductForStickers] = useState<Product | null>(null);

  // Debounce search so server queries don't spam per keystroke
  useEffect(() => {
    const timer = setTimeout(() => {
      setDebouncedSearch(search.trim());
    }, 250);
    return () => clearTimeout(timer);
  }, [search]);

  const loadData = async () => {
    setLoading(true);
    setPageError(null);
    try {
      const [prods, cats] = await Promise.all([
        api.getProducts({
          search: debouncedSearch || undefined,
          limit: 500,
        }),
        api.getCategories(),
      ]);
      setProducts(prods);
      setCategories(cats);
    } catch (err: unknown) {
      setPageError(getErrorMessage(err, "Failed to load products & categories"));
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadData();
  }, [debouncedSearch]);

  // Derived Telemetry & Filtering
  const catalogueStats = useMemo(() => {
    let totalCostVal = 0;
    let totalRetailVal = 0;
    let inStockCount = 0;
    let lowStockCount = 0;
    let outOfStockCount = 0;

    products.forEach((p) => {
      const qty = Math.max(0, p.current_stock || 0);
      totalCostVal += qty * (p.purchase_cost || 0);
      totalRetailVal += qty * (p.selling_price || 0);

      if (p.current_stock <= 0) {
        outOfStockCount += 1;
      } else if (p.current_stock <= p.reorder_threshold) {
        lowStockCount += 1;
      } else {
        inStockCount += 1;
      }
    });

    const uniqueSections = new Set(categories.map((c) => c.section_name || "General")).size;

    return {
      totalSkus: products.length,
      inStockCount,
      lowStockCount,
      outOfStockCount,
      attentionCount: lowStockCount + outOfStockCount,
      totalCostVal,
      totalRetailVal,
      categoriesCount: categories.length,
      uniqueSections,
    };
  }, [products, categories]);

  // Category metrics computed from loaded catalogue
  const categoryStats = useMemo(() => {
    const map = new Map<number, { skuCount: number; totalUnits: number; costValue: number }>();
    products.forEach((p) => {
      if (!p.category_id) return;
      const prev = map.get(p.category_id) || { skuCount: 0, totalUnits: 0, costValue: 0 };
      const qty = Math.max(0, p.current_stock || 0);
      prev.skuCount += 1;
      prev.totalUnits += qty;
      prev.costValue += qty * (p.purchase_cost || 0);
      map.set(p.category_id, prev);
    });
    return map;
  }, [products]);

  const topCategoryBreakdown = useMemo(() => {
    return categories
      .map((cat) => {
        const st = categoryStats.get(cat.id);
        return {
          id: cat.id,
          name: cat.name,
          section: cat.section_name,
          skuCount: st?.skuCount ?? (cat.product_count || 0),
          costValue: st?.costValue ?? 0,
        };
      })
      .filter((c) => c.skuCount > 0)
      .sort((a, b) => b.skuCount - a.skuCount || b.costValue - a.costValue)
      .slice(0, 5);
  }, [categories, categoryStats]);

  const filteredProducts = useMemo(() => {
    const q = search.trim().toLowerCase();
    return products.filter((p) => {
      if (q) {
        const matchName = p.name.toLowerCase().includes(q);
        const matchSku = (p.sku || "").toLowerCase().includes(q);
        const matchBarcode = (p.barcode || "").toLowerCase().includes(q);
        const matchCat = (p.category_name || "").toLowerCase().includes(q);
        if (!matchName && !matchSku && !matchBarcode && !matchCat) return false;
      }
      if (selectedCategory && p.category_id !== selectedCategory) return false;

      if (stockFilter === "OUT_OF_STOCK" && p.current_stock > 0) return false;
      if (
        stockFilter === "LOW_STOCK" &&
        (p.current_stock <= 0 || p.current_stock > p.reorder_threshold)
      ) {
        return false;
      }
      if (stockFilter === "IN_STOCK" && p.current_stock <= p.reorder_threshold) return false;

      return true;
    });
  }, [products, search, selectedCategory, stockFilter]);

  const filteredCategories = useMemo(() => {
    const q = search.trim().toLowerCase();
    if (!q) return categories;
    return categories.filter(
      (c) =>
        c.name.toLowerCase().includes(q) ||
        c.section_name.toLowerCase().includes(q) ||
        (c.description || "").toLowerCase().includes(q)
    );
  }, [categories, search]);

  const hasActiveFilters =
    search.trim() !== "" || selectedCategory !== undefined || stockFilter !== "ALL";

  const clearFilters = () => {
    setSearch("");
    setSelectedCategory(undefined);
    setStockFilter("ALL");
  };

  const handleExportCsv = async () => {
    setIsExporting(true);
    setPageError(null);
    try {
      const csvText = await api.exportProductsCsv();
      const blob = new Blob([csvText], { type: "text/csv;charset=utf-8;" });
      const url = URL.createObjectURL(blob);
      const link = document.createElement("a");
      link.href = url;
      link.setAttribute("download", `smartstock_products_${toLocalISODate(new Date())}.csv`);
      document.body.appendChild(link);
      link.click();
      document.body.removeChild(link);
      URL.revokeObjectURL(url);
    } catch (err: unknown) {
      setPageError(getErrorMessage(err, "Failed to export product catalogue"));
    } finally {
      setIsExporting(false);
    }
  };

  const resetCreateForm = () => {
    setNewProdName("");
    setNewProdSku("");
    setNewProdBarcode("");
    setNewProdCategory(undefined);
    setNewProdUnit("piece");
    setNewProdCost("0");
    setNewProdPrice("");
    setNewProdStock("0");
    setNewProdThreshold("10");
    setNewProdTax(0);
    setModalError(null);
  };

  const handleCreateProduct = async (e: React.FormEvent) => {
    e.preventDefault();
    setModalError(null);
    const costVal = Number(newProdCost) || 0;
    const priceVal = Number(newProdPrice);
    if (!newProdName.trim()) {
      setModalError("Please enter a valid product name.");
      return;
    }
    if (isNaN(priceVal) || priceVal < 0) {
      setModalError("Please enter a valid selling price.");
      return;
    }

    setCreateSubmitting(true);
    try {
      await api.createProduct({
        name: newProdName.trim(),
        sku: newProdSku.trim() || undefined,
        barcode: newProdBarcode.trim() || undefined,
        category_id: newProdCategory,
        unit: newProdUnit,
        purchase_cost: costVal,
        selling_price: priceVal,
        initial_stock: Number(newProdStock) || 0,
        reorder_threshold: Number(newProdThreshold) || 0,
        tax_rate_percent: Number(newProdTax) || 0,
      });
      setIsCreateModalOpen(false);
      resetCreateForm();
      await loadData();
    } catch (err: unknown) {
      setModalError(getErrorMessage(err, "Failed to create product"));
    } finally {
      setCreateSubmitting(false);
    }
  };

  const openEditModal = (p: Product) => {
    setEditingProduct(p);
    setEditProdName(p.name);
    setEditProdSku(p.sku || "");
    setEditProdBarcode(p.barcode || "");
    setEditProdCategory(p.category_id);
    setEditProdUnit(p.unit);
    setEditProdCost(String(p.purchase_cost));
    setEditProdPrice(String(p.selling_price));
    setEditProdThreshold(String(p.reorder_threshold));
    setEditProdTax(p.tax_rate_percent);
    setEditModalError(null);
    setIsEditModalOpen(true);
  };

  const handleUpdateProduct = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!editingProduct) return;
    setEditModalError(null);
    const priceVal = Number(editProdPrice);
    if (!editProdName.trim()) {
      setEditModalError("Product name is required.");
      return;
    }
    if (isNaN(priceVal) || priceVal < 0) {
      setEditModalError("Selling price must be 0 or greater.");
      return;
    }

    setEditSubmitting(true);
    try {
      await api.updateProduct(editingProduct.id, {
        name: editProdName.trim(),
        sku: editProdSku.trim() || undefined,
        barcode: editProdBarcode.trim() || undefined,
        category_id: editProdCategory || null,
        unit: editProdUnit,
        purchase_cost: Number(editProdCost) || 0,
        selling_price: priceVal,
        reorder_threshold: Number(editProdThreshold) || 0,
        tax_rate_percent: Number(editProdTax) || 0,
      });
      setIsEditModalOpen(false);
      setEditingProduct(null);
      await loadData();
    } catch (err: unknown) {
      setEditModalError(getErrorMessage(err, "Failed to update product"));
    } finally {
      setEditSubmitting(false);
    }
  };

  const openCategoryCreateModal = () => {
    setEditingCategory(null);
    setCatName("");
    setCatSection("Aisle 1");
    setCatDesc("");
    setCatModalError(null);
    setIsCategoryModalOpen(true);
  };

  const openCategoryEditModal = (c: Category) => {
    setEditingCategory(c);
    setCatName(c.name);
    setCatSection(c.section_name || "General");
    setCatDesc(c.description || "");
    setCatModalError(null);
    setIsCategoryModalOpen(true);
  };

  const handleSaveCategory = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!catName.trim()) {
      setCatModalError("Category name is required.");
      return;
    }
    setCatModalSubmitting(true);
    setCatModalError(null);
    try {
      if (editingCategory) {
        await api.updateCategory(editingCategory.id, {
          name: catName.trim(),
          section_name: catSection.trim() || "General",
          description: catDesc.trim() || undefined,
        });
      } else {
        const created = await api.createCategory({
          name: catName.trim(),
          section_name: catSection.trim() || "General",
          description: catDesc.trim() || undefined,
        });
        if (isCreateModalOpen) setNewProdCategory(created.id);
        if (isEditModalOpen) setEditProdCategory(created.id);
      }
      await loadData();
      setIsCategoryModalOpen(false);
      setEditingCategory(null);
      setCatName("");
      setCatDesc("");
    } catch (err: unknown) {
      setCatModalError(getErrorMessage(err, "Failed to save category"));
    } finally {
      setCatModalSubmitting(false);
    }
  };

  const handleConfirmArchive = async () => {
    if (!archiveTarget) return;
    setArchiving(true);
    setArchiveError(null);
    try {
      if (archiveTarget.type === "product") {
        await api.archiveProduct(archiveTarget.id);
      } else {
        await api.archiveCategory(archiveTarget.id);
        if (selectedCategory === archiveTarget.id) {
          setSelectedCategory(undefined);
        }
      }
      setArchiveTarget(null);
      await loadData();
    } catch (err: unknown) {
      setArchiveError(getErrorMessage(err, `Failed to archive ${archiveTarget.type}`));
    } finally {
      setArchiving(false);
    }
  };

  const handlePreviewCSV = async (file: File) => {
    setImportFile(file);
    setImportError(null);
    try {
      const res = await api.previewProductsCSV(file);
      setPreviewResult(res);
    } catch (err: unknown) {
      setImportError(getErrorMessage(err, "Failed to preview CSV file"));
    }
  };

  const handleExecuteImport = async () => {
    if (!importFile) return;
    setImporting(true);
    setImportError(null);
    try {
      const res = await api.executeProductsCSV(importFile);
      setImportSuccessResult(res);
      setPreviewResult(null);
      await loadData();
    } catch (err: unknown) {
      setImportError(getErrorMessage(err, "Failed to import CSV products"));
    } finally {
      setImporting(false);
    }
  };

  const marginPreviewCreate = useMemo(() => {
    const c = Number(newProdCost) || 0;
    const p = Number(newProdPrice) || 0;
    if (p <= 0) return null;
    const margin = ((p - c) / p) * 100;
    return { profit: p - c, margin };
  }, [newProdCost, newProdPrice]);

  return (
    <div className="max-w-7xl mx-auto pb-2">
      {/* Product Catalogue Terminal */}
      <div className="rounded-2xl bg-[#0D121D]/90 border border-white/[0.08] shadow-sm relative overflow-hidden backdrop-blur-xl">
        {/* 1. Terminal Header & Primary Toolbar */}
        <div className="relative z-10 flex flex-col lg:flex-row lg:items-center justify-between gap-4 px-5 sm:px-7 py-4 border-b border-white/[0.08]">
          <div className="flex items-center gap-3 min-w-0">
            <div className="w-8 h-8 rounded-lg bg-white/[0.04] border border-white/10 text-[#6EE7B7] flex items-center justify-center shrink-0">
              <Package className="w-4 h-4 text-[#6EE7B7]" />
            </div>
            <div className="min-w-0">
              <div className="flex flex-wrap items-center gap-2">
                <span className="text-xs font-semibold text-[#6EE7B7] tracking-wider uppercase">
                  {t("navProducts")}
                </span>
                <span className="text-[10.5px] font-mono px-2 py-0.5 rounded-md bg-white/[0.06] border border-white/[0.1] text-[#A1AEBB] tabular-nums">
                  {catalogueStats.totalSkus} SKUs · {catalogueStats.categoriesCount}{" "}
                  {catalogueStats.categoriesCount === 1 ? "Category" : "Categories"}
                </span>
              </div>
              <p className="text-[11.5px] text-[#A1AEBB] mt-0.5">
                {isKn
                  ? "ಅಂಗಡಿ ವಸ್ತುಗಳ ಕ್ಯಾಟಲಾಗ್, ವಿಭಾಗಗಳು, ಬೆಲೆ, ಬಾರ್‌ಕೋಡ್ ಲೇಬಲ್ ಮತ್ತು ಕನಿಷ್ಠ ದಾಸ್ತಾನು ನಿರ್ವಹಣೆ"
                  : "Manage store SKUs, aisle sections, barcodes, wholesale margins & reorder thresholds"}
              </p>
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-2 shrink-0">
            <button
              type="button"
              onClick={loadData}
              className="liquid-btn-secondary p-2 rounded-lg text-[#A1AEBB] hover:text-[#F8FAFC] shrink-0"
              title={t("refresh")}
              aria-label={t("refresh")}
            >
              <RefreshCw className={`w-4 h-4 ${loading ? "animate-spin text-[#5EEAD4]" : ""}`} />
            </button>

            <button
              type="button"
              onClick={openCategoryCreateModal}
              className="liquid-btn-secondary px-3 py-2 rounded-lg text-xs font-semibold flex items-center gap-1.5 whitespace-nowrap shrink-0"
            >
              <FolderPlus className="w-3.5 h-3.5 text-[#5EEAD4]" />
              <span>{isKn ? "+ ವರ್ಗ" : "+ Category"}</span>
            </button>

            <button
              type="button"
              onClick={handleExportCsv}
              disabled={isExporting}
              className="liquid-btn-secondary px-3 py-2 rounded-xl text-xs font-semibold flex items-center gap-1.5 whitespace-nowrap shrink-0 disabled:opacity-50"
              title="Download catalogue as Excel/CSV"
            >
              <Download className="w-3.5 h-3.5 text-[#7DD3FC]" />
              <span>{isExporting ? "Exporting..." : "Export"}</span>
            </button>

            <button
              type="button"
              onClick={() => {
                setImportFile(null);
                setPreviewResult(null);
                setImportSuccessResult(null);
                setImportError(null);
                setIsImportModalOpen(true);
              }}
              className="liquid-btn-secondary px-3 py-2 rounded-xl text-xs font-semibold flex items-center gap-1.5 whitespace-nowrap shrink-0"
            >
              <Upload className="w-3.5 h-3.5 text-[#A78BFA]" />
              <span>Import CSV</span>
            </button>

            <button
              type="button"
              onClick={() => {
                resetCreateForm();
                setIsCreateModalOpen(true);
              }}
              className="liquid-btn-primary px-3.5 py-2 rounded-xl text-xs font-bold flex items-center gap-1.5 whitespace-nowrap shrink-0"
            >
              <Plus className="w-4 h-4" />
              <span>{isKn ? "ಉತ್ಪನ್ನ ಸೇರಿಸಿ" : "Add Product"}</span>
            </button>
          </div>
        </div>

        {/* Workspace Mode Sub-bar (Catalogue vs Categories & Aisles) */}
        <div className="relative z-10 px-5 sm:px-7 pt-2.5 flex items-center justify-between border-b border-white/[0.08] bg-[#080B10]/20">
          <div className="flex items-center gap-6 text-xs font-semibold">
            <button
              type="button"
              onClick={() => setActiveTab("CATALOGUE")}
              className={`pb-2.5 relative transition-all whitespace-nowrap ${
                activeTab === "CATALOGUE"
                  ? "text-[#F8FAFC] font-bold"
                  : "text-[#A1AEBB] hover:text-[#F8FAFC]"
              }`}
            >
              {isKn ? "ಉತ್ಪನ್ನಗಳ ಪಟ್ಟಿ" : "Catalogue"}
              <span className="ml-1.5 text-[10.5px] font-mono text-[#A1AEBB] tabular-nums">
                ({catalogueStats.totalSkus})
              </span>
              {activeTab === "CATALOGUE" && (
                <span className="absolute bottom-0 left-0 right-0 h-0.5 bg-[#6EE7B7] rounded-full" />
              )}
            </button>

            <button
              type="button"
              onClick={() => setActiveTab("CATEGORIES")}
              className={`pb-2.5 relative transition-all whitespace-nowrap ${
                activeTab === "CATEGORIES"
                  ? "text-[#F8FAFC] font-bold"
                  : "text-[#A1AEBB] hover:text-[#F8FAFC]"
              }`}
            >
              {isKn ? "ವರ್ಗಗಳು ಮತ್ತು ವಿಭಾಗಗಳು" : "Categories & Aisles"}
              <span className="ml-1.5 text-[10.5px] font-mono text-[#A1AEBB] tabular-nums">
                ({categories.length})
              </span>
              {activeTab === "CATEGORIES" && (
                <span className="absolute bottom-0 left-0 right-0 h-0.5 bg-[#6EE7B7] rounded-full" />
              )}
            </button>
          </div>

          <span className="hidden sm:inline-flex items-center gap-1.5 text-[10.5px] font-mono text-[#A1AEBB]/80 pb-2">
            <span>Real-time GST &amp; barcode pricing</span>
          </span>
        </div>

        {/* 2. Cardless Architectural 4-Column KPI Telemetry Strip */}
        <div className="relative z-10 grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 divide-y sm:divide-y-0 sm:divide-x divide-white/[0.08] border-b border-white/[0.08]">
          {/* Col 1: Active SKUs */}
          <div className="px-5 sm:px-6 py-4 flex flex-col justify-between">
            <div className="flex items-center justify-between gap-2">
              <span className="text-[10.5px] font-semibold uppercase tracking-[0.11em] text-[#A1AEBB] whitespace-nowrap">
                {isKn ? "ಸಕ್ರಿಯ ಉತ್ಪನ್ನಗಳು" : "Active Catalogue"}
              </span>
              <span className="inline-flex items-center gap-1.5 text-[11px] font-medium text-[#6EE7B7] tabular-nums whitespace-nowrap">
                <span className="w-1.5 h-1.5 rounded-full bg-[#6EE7B7]" />
                {catalogueStats.inStockCount} healthy
              </span>
            </div>
            <div className="text-2xl sm:text-[28px] font-extrabold text-[#F8FAFC] tracking-tight tabular-nums mt-2">
              {catalogueStats.totalSkus}{" "}
              <span className="text-xs font-medium text-[#A1AEBB]">
                {catalogueStats.totalSkus === 1 ? "SKU" : "SKUs"}
              </span>
            </div>
            <div className="mt-2.5 flex items-center justify-between text-[11px] text-[#A1AEBB] tabular-nums">
              <span>Low: {catalogueStats.lowStockCount}</span>
              <span className={catalogueStats.outOfStockCount > 0 ? "text-[#FB7185] font-semibold" : ""}>
                Out: {catalogueStats.outOfStockCount}
              </span>
            </div>
          </div>

          {/* Col 2: Stock Valuation (Cost vs Retail) */}
          <div className="px-5 sm:px-6 py-4 flex flex-col justify-between">
            <div className="flex items-center justify-between gap-2">
              <span className="text-[10.5px] font-semibold uppercase tracking-[0.1em] text-[#A1AEBB] whitespace-nowrap">
                {isKn ? "ದಾಸ್ತಾನು ವೆಚ್ಚ ಮೌಲ್ಯ" : "Stock Value (Cost)"}
              </span>
              <span className="text-[11px] font-medium text-[#7DD3FC] whitespace-nowrap">
                Cost Basis
              </span>
            </div>
            <div className="text-2xl sm:text-[28px] font-extrabold text-[#F8FAFC] tracking-tight tabular-nums mt-2">
              {formatMoney(catalogueStats.totalCostVal)}
            </div>
            <div className="mt-2.5 flex items-center justify-between text-[11px] text-[#A1AEBB] tabular-nums">
              <span>
                Retail Value:{" "}
                <strong className="text-[#7DD3FC] font-semibold">
                  {formatMoney(catalogueStats.totalRetailVal)}
                </strong>
              </span>
            </div>
          </div>

          {/* Col 3: Reorder Watchlist */}
          <div className="px-5 sm:px-6 py-4 flex flex-col justify-between">
            <div className="flex items-center justify-between gap-2">
              <span className="text-[10.5px] font-semibold uppercase tracking-[0.11em] text-[#A1AEBB] whitespace-nowrap">
                {isKn ? "ಕಡಿಮೆ ದಾಸ್ತಾನು ಎಚ್ಚರಿಕೆ" : "Reorder Attention"}
              </span>
              {catalogueStats.attentionCount > 0 ? (
                <button
                  type="button"
                  onClick={() => {
                    setActiveTab("CATALOGUE");
                    setStockFilter(
                      catalogueStats.lowStockCount > 0 ? "LOW_STOCK" : "OUT_OF_STOCK"
                    );
                  }}
                  className="text-[11px] font-semibold text-[#FBBF24] hover:underline whitespace-nowrap"
                >
                  Inspect Alerts →
                </button>
              ) : (
                <span className="text-[11px] font-semibold text-[#6EE7B7]">Stock Optimal</span>
              )}
            </div>
            <div
              className={`text-2xl sm:text-[28px] font-extrabold tracking-tight tabular-nums mt-2 ${
                catalogueStats.outOfStockCount > 0
                  ? "text-[#FB7185]"
                  : catalogueStats.lowStockCount > 0
                  ? "text-[#FBBF24]"
                  : "text-[#6EE7B7]"
              }`}
            >
              {catalogueStats.attentionCount}{" "}
              <span className="text-xs font-medium text-[#A1AEBB]">
                {catalogueStats.attentionCount === 1 ? "item" : "items"}
              </span>
            </div>
            <div className="mt-2.5 flex items-center justify-between text-[11px] text-[#A1AEBB] tabular-nums">
              <span>{catalogueStats.lowStockCount} low buffer</span>
              <span className={catalogueStats.outOfStockCount > 0 ? "text-[#FB7185]" : ""}>
                {catalogueStats.outOfStockCount} depleted
              </span>
            </div>
          </div>

          {/* Col 4: Store Categories & Aisles */}
          <div className="px-5 sm:px-6 py-4 flex flex-col justify-between">
            <div className="flex items-center justify-between gap-2">
              <span className="text-[10.5px] font-semibold uppercase tracking-[0.11em] text-[#A1AEBB] whitespace-nowrap">
                {isKn ? "ಅಂಗಡಿ ವರ್ಗಗಳು" : "Categories & Aisles"}
              </span>
              <button
                type="button"
                onClick={() =>
                  setActiveTab(activeTab === "CATALOGUE" ? "CATEGORIES" : "CATALOGUE")
                }
                className="text-[11px] font-semibold text-[#A78BFA] hover:underline whitespace-nowrap"
              >
                {activeTab === "CATALOGUE" ? "Manage Aisles →" : "View Catalogue →"}
              </button>
            </div>
            <div className="text-2xl sm:text-[28px] font-extrabold text-[#F8FAFC] tracking-tight tabular-nums mt-2">
              {catalogueStats.categoriesCount}{" "}
              <span className="text-xs font-medium text-[#A1AEBB]">
                across {catalogueStats.uniqueSections} aisles
              </span>
            </div>
            <div className="mt-2.5 flex items-center justify-between text-[11px] text-[#A1AEBB]">
              <span>Shelf & section mapping</span>
              <span className="text-[#A78BFA] font-medium">Organized</span>
            </div>
          </div>
        </div>

        {/* 3. Integrated Category SKU Distribution Bar */}
        {topCategoryBreakdown.length > 0 && activeTab === "CATALOGUE" && (
          <div className="relative z-10 px-5 sm:px-7 py-3 border-b border-white/[0.08] bg-[#080B10]/20 space-y-2">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <span className="text-[10.5px] font-semibold uppercase tracking-[0.12em] text-[#A1AEBB]">
                {isKn ? "ಪ್ರಮುಖ ವರ್ಗಗಳ ಹಂಚಿಕೆ" : "Top Category Mix (Click to Filter)"}
              </span>
              <div className="flex flex-wrap items-center gap-3 text-[11px]">
                {topCategoryBreakdown.map((cat, idx) => {
                  const isFiltered = selectedCategory === cat.id;
                  const dotClass = SPECTRUM_DOT_STYLES[idx % SPECTRUM_DOT_STYLES.length];
                  return (
                    <button
                      key={cat.id}
                      type="button"
                      onClick={() =>
                        setSelectedCategory(isFiltered ? undefined : cat.id)
                      }
                      className={`inline-flex items-center gap-1.5 transition-opacity tabular-nums ${
                        selectedCategory !== undefined && !isFiltered
                          ? "opacity-45 hover:opacity-85"
                          : "opacity-100"
                      }`}
                    >
                      <span className={`w-2 h-2 rounded-full ${dotClass}`} />
                      <span className="text-[#A1AEBB] font-medium">
                        <KannadaText text={cat.name} />
                      </span>
                      <span className="text-[#F8FAFC] font-semibold">{cat.skuCount}</span>
                    </button>
                  );
                })}
              </div>
            </div>

            <div className="h-1.5 w-full rounded-full bg-white/[0.06] overflow-hidden flex gap-px">
              {topCategoryBreakdown.map((cat, idx) => {
                const totalShown = topCategoryBreakdown.reduce((s, c) => s + c.skuCount, 0);
                const pct = totalShown > 0 ? (cat.skuCount / totalShown) * 100 : 0;
                const dotClass = SPECTRUM_DOT_STYLES[idx % SPECTRUM_DOT_STYLES.length];
                return (
                  <div
                    key={cat.id}
                    style={{ width: `${pct}%` }}
                    title={`${cat.name} (${cat.section}): ${cat.skuCount} SKUs`}
                    className={`h-full transition-all duration-500 ${dotClass}`}
                  />
                );
              })}
            </div>
          </div>
        )}

        {/* 4. Integrated Search, Stock Underline Tabs & Category Filter */}
        <div className="relative z-10 px-5 sm:px-7 py-3 border-b border-white/[0.08] flex flex-col lg:flex-row lg:items-center justify-between gap-3">
          {/* Search + Camera Scanner */}
          <div className="flex items-center gap-2 flex-1 lg:max-w-md">
            <div className="relative flex-1">
              <Search className="w-3.5 h-3.5 absolute left-3 top-1/2 -translate-y-1/2 text-[#A1AEBB]" />
              <input
                type="text"
                placeholder={
                  activeTab === "CATALOGUE"
                    ? isKn
                      ? "ಉತ್ಪನ್ನ, SKU ಅಥವಾ ಬಾರ್‌ಕೋಡ್ ಹುಡುಕಿ..."
                      : "Search by product name, SKU, or barcode..."
                    : isKn
                    ? "ವರ್ಗ ಅಥವಾ ವಿಭಾಗ ಹುಡುಕಿ..."
                    : "Search categories or shop aisles..."
                }
                value={search}
                onChange={(e) => setSearch(e.target.value)}
                className="w-full pl-9 pr-8 py-1.5 rounded-xl bg-[#080B10]/70 border border-white/[0.12] text-xs text-[#F8FAFC] placeholder-[#A1AEBB]/60 focus:border-[#5EEAD4] focus:outline-none focus:ring-2 focus:ring-[#5EEAD4]/20 transition-all"
              />
              {search && (
                <button
                  type="button"
                  onClick={() => setSearch("")}
                  className="absolute right-2.5 top-1/2 -translate-y-1/2 text-[#A1AEBB] hover:text-[#F8FAFC]"
                  aria-label="Clear product search"
                >
                  <X className="w-3.5 h-3.5" />
                </button>
              )}
            </div>

            {activeTab === "CATALOGUE" && (
              <button
                type="button"
                onClick={() => setShowCameraScanner(true)}
                className="liquid-btn-secondary p-1.5 rounded-xl text-[#6EE7B7] hover:border-[#5EEAD4]/40 shrink-0"
                title="Scan barcode with camera to locate product"
                aria-label="Scan barcode with camera"
              >
                <Camera className="w-4 h-4" />
              </button>
            )}
          </div>

          {activeTab === "CATALOGUE" && (
            <div className="flex flex-wrap items-center justify-between lg:justify-end gap-5">
              {/* Stock Filter Underline Tabs */}
              <div className="flex items-center gap-4 text-xs font-semibold">
                {(
                  [
                    { key: "ALL", label: isKn ? "ಎಲ್ಲಾ" : "All", count: catalogueStats.totalSkus },
                    { key: "IN_STOCK", label: isKn ? "ಲಭ್ಯ" : "In Stock", count: catalogueStats.inStockCount },
                    { key: "LOW_STOCK", label: isKn ? "ಕಡಿಮೆ" : "Low Stock", count: catalogueStats.lowStockCount },
                    { key: "OUT_OF_STOCK", label: isKn ? "ಖಾಲಿ" : "Out", count: catalogueStats.outOfStockCount },
                  ] as const
                ).map((tab) => {
                  const isActive = stockFilter === tab.key;
                  return (
                    <button
                      key={tab.key}
                      type="button"
                      onClick={() => setStockFilter(tab.key)}
                      className={`pb-1.5 relative transition-all whitespace-nowrap ${
                        isActive ? "text-[#F8FAFC] font-bold" : "text-[#A1AEBB] hover:text-[#F8FAFC]"
                      }`}
                    >
                      {tab.label}
                      <span className="ml-1 text-[10.5px] font-mono text-[#A1AEBB] tabular-nums">
                        ({tab.count})
                      </span>
                      {isActive && (
                        <span
                          className={`absolute bottom-0 left-0 right-0 h-0.5 rounded-full ${
                            tab.key === "OUT_OF_STOCK"
                              ? "bg-[#FB7185] shadow-[0_0_8px_#FB7185]"
                              : tab.key === "LOW_STOCK"
                              ? "bg-[#FBBF24] shadow-[0_0_8px_#FBBF24]"
                              : "bg-[#6EE7B7] shadow-[0_0_8px_#5EEAD4]"
                          }`}
                        />
                      )}
                    </button>
                  );
                })}
              </div>

              {/* Category Select */}
              <div className="flex items-center gap-2 shrink-0">
                <Filter className="w-3.5 h-3.5 text-[#A1AEBB]" />
                <select
                  value={selectedCategory || ""}
                  onChange={(e) =>
                    setSelectedCategory(e.target.value ? Number(e.target.value) : undefined)
                  }
                  aria-label="Filter by category"
                  className="px-3 py-1.5 bg-[#080B10]/80 border border-white/[0.12] rounded-xl text-xs font-medium text-[#F8FAFC] focus:border-[#5EEAD4] focus:outline-none focus:ring-2 focus:ring-[#5EEAD4]/20 transition-all"
                >
                  <option value="" className="bg-[#111722] text-[#F8FAFC]">
                    All Categories & Sections
                  </option>
                  {categories.map((c) => (
                    <option key={c.id} value={c.id} className="bg-[#111722] text-[#F8FAFC]">
                      {tData(c.section_name)} › {tData(c.name)}
                    </option>
                  ))}
                </select>
              </div>
            </div>
          )}
        </div>

        {/* Page-level inline error banner */}
        {pageError && (
          <div className="relative z-10 px-5 sm:px-7 py-2.5 bg-[#FB7185]/12 border-b border-[#FB7185]/30 text-[#FB7185] text-xs flex items-center justify-between gap-3">
            <div className="flex items-center gap-2">
              <AlertCircle className="w-4 h-4 shrink-0" />
              <span>{pageError}</span>
            </div>
            <button
              type="button"
              onClick={() => setPageError(null)}
              className="text-[#FB7185]/80 hover:text-[#FB7185]"
              aria-label="Dismiss error"
            >
              <X className="w-3.5 h-3.5" />
            </button>
          </div>
        )}

        {/* 5. Main Tab Body */}
        <div className="relative z-10">
          {loading ? (
            <div className="py-16 text-center text-[#A1AEBB] text-xs space-y-2.5">
              <RefreshCw className="w-5 h-5 animate-spin mx-auto text-[#5EEAD4]" />
              <div>{t("loading")}</div>
            </div>
          ) : activeTab === "CATALOGUE" ? (
            filteredProducts.length === 0 ? (
              <div className="py-12 px-6 flex flex-col items-center justify-center text-center">
                <div className="w-11 h-11 rounded-full bg-white/[0.04] border border-[#5EEAD4]/35 flex items-center justify-center text-[#6EE7B7] shadow-[0_0_20px_rgba(94,234,212,0.12)] mb-3">
                  <Package className="w-5 h-5" />
                </div>
                <h3 className="text-sm font-bold text-[#F8FAFC] tracking-tight">
                  {hasActiveFilters
                    ? "No Products Match Active Filters"
                    : "No Products in Store Catalogue"}
                </h3>
                <p className="text-xs text-[#A1AEBB] max-w-md mt-1.5 mb-5 leading-relaxed">
                  {hasActiveFilters
                    ? "Adjust your search term, stock status tab, or category filter to inspect items."
                    : "Add individual store SKUs or bulk-import a spreadsheet CSV to start billing and tracking stock."}
                </p>
                <div className="flex flex-wrap items-center justify-center gap-2.5">
                  {hasActiveFilters && (
                    <button
                      type="button"
                      onClick={clearFilters}
                      className="liquid-btn-secondary px-3.5 py-2 rounded-xl text-xs font-semibold"
                    >
                      Reset Filters
                    </button>
                  )}
                  <button
                    type="button"
                    onClick={() => setIsImportModalOpen(true)}
                    className="liquid-btn-secondary px-3.5 py-2 rounded-xl text-xs font-semibold flex items-center gap-1.5"
                  >
                    <Upload className="w-3.5 h-3.5 text-[#A78BFA]" />
                    <span>Import CSV</span>
                  </button>
                  <button
                    type="button"
                    onClick={() => {
                      resetCreateForm();
                      setIsCreateModalOpen(true);
                    }}
                    className="liquid-btn-primary px-4 py-2 rounded-xl text-xs font-bold flex items-center gap-1.5"
                  >
                    <Plus className="w-3.5 h-3.5" />
                    <span>Add Product</span>
                  </button>
                </div>
              </div>
            ) : (
              <>
                {/* Desktop Product Table (>=md) */}
                <div className="hidden md:block overflow-x-auto">
                  <table className="w-full text-left text-xs">
                    <thead className="bg-[#080B10]/35 border-b border-white/[0.08] text-[10.5px] text-[#A1AEBB] font-semibold uppercase tracking-[0.1em]">
                      <tr>
                        <th className="px-4 sm:px-6 py-3">Product & Unit</th>
                        <th className="px-2.5 py-3 whitespace-nowrap">SKU / Barcode</th>
                        <th className="px-2.5 py-3">Section · Category</th>
                        <th className="px-2.5 py-3 text-right whitespace-nowrap">Cost & Margin</th>
                        <th className="px-2.5 py-3 text-right whitespace-nowrap">Selling Price</th>
                        <th className="px-2.5 py-3 text-right whitespace-nowrap">Stock Level</th>
                        <th className="px-2.5 py-3 text-center">Status</th>
                        <th className="px-4 sm:px-6 py-3 text-right">Actions</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-white/[0.06]">
                      {filteredProducts.map((p) => {
                        const isOut = p.current_stock <= 0;
                        const isLow = !isOut && p.current_stock <= p.reorder_threshold;
                        const marginPct =
                          p.selling_price > 0
                            ? ((p.selling_price - p.purchase_cost) / p.selling_price) * 100
                            : 0;

                        return (
                          <tr
                            key={p.id}
                            className="border-l-2 border-l-transparent hover:border-l-[#5EEAD4]/75 hover:bg-white/[0.025] transition-all"
                          >
                            <td className="px-4 sm:px-6 py-3">
                              <div className="font-semibold text-[#F8FAFC] text-[13px] leading-snug">
                                <KannadaText text={p.name} />
                              </div>
                              <div className="text-[10.5px] text-[#A1AEBB] mt-0.5 flex items-center gap-1.5">
                                <span>
                                  {isKn ? "ಪ್ರಮಾಣ:" : "Unit:"} <KannadaText text={p.unit} />
                                </span>
                              </div>
                            </td>

                            <td className="px-2.5 py-3 font-mono text-[11px] text-[#A1AEBB] tabular-nums whitespace-nowrap">
                              <div className="text-[#F8FAFC]/85">{p.sku || "—"}</div>
                              <div className="text-[10px] text-[#A1AEBB]/70">
                                {p.barcode || "No barcode"}
                              </div>
                            </td>

                            <td className="px-2.5 py-3 whitespace-nowrap">
                              <span className="inline-flex items-center gap-1 px-2.5 py-0.5 rounded-lg text-[10.5px] font-medium bg-white/[0.05] border border-white/[0.1] text-[#A1AEBB]">
                                <span className="text-[#7DD3FC]">
                                  <KannadaText text={p.section_name || "General"} />
                                </span>
                                <span className="text-white/25">›</span>
                                <span className="text-[#F8FAFC]">
                                  <KannadaText text={p.category_name || "General"} />
                                </span>
                              </span>
                            </td>

                            <td className="px-2.5 py-3 text-right whitespace-nowrap tabular-nums">
                              <div className="font-mono text-[#A1AEBB]">
                                {formatMoney(p.purchase_cost)}
                              </div>
                              {p.selling_price > 0 && p.purchase_cost > 0 && (
                                <div
                                  className={`text-[10px] font-mono ${
                                    marginPct >= 15
                                      ? "text-[#6EE7B7]"
                                      : marginPct >= 0
                                      ? "text-[#7DD3FC]"
                                      : "text-[#FB7185]"
                                  }`}
                                >
                                  {marginPct.toFixed(1)}% margin
                                </div>
                              )}
                            </td>

                            <td className="px-2.5 py-3 text-right whitespace-nowrap tabular-nums">
                              <div className="font-mono font-bold text-[13px] text-[#F8FAFC]">
                                {formatMoney(p.selling_price)}
                              </div>
                              {p.tax_rate_percent > 0 && (
                                <div className="text-[10px] text-[#A1AEBB]/80">
                                  GST {p.tax_rate_percent}%
                                </div>
                              )}
                            </td>

                            <td className="px-2.5 py-3 text-right whitespace-nowrap tabular-nums">
                              <div
                                className={`font-mono font-bold text-[13px] ${
                                  isOut
                                    ? "text-[#FB7185]"
                                    : isLow
                                    ? "text-[#FBBF24]"
                                    : "text-[#6EE7B7]"
                                }`}
                              >
                                {p.current_stock} <KannadaText text={p.unit} />
                              </div>
                              <div className="text-[10px] text-[#A1AEBB]/75">
                                {isKn ? "ಕನಿಷ್ಠ:" : "Min:"} {p.reorder_threshold}
                              </div>
                            </td>

                            <td className="px-2.5 py-3 text-center whitespace-nowrap">
                              {isOut ? (
                                <span className="inline-flex items-center gap-1 px-2.5 py-0.5 rounded-lg text-[10.5px] font-bold bg-[#FB7185]/12 text-[#FB7185] border border-[#FB7185]/35">
                                  {isKn ? "ಖಾಲಿಯಾಗಿದೆ (Out)" : "Out of Stock"}
                                </span>
                              ) : isLow ? (
                                <span className="inline-flex items-center gap-1 px-2.5 py-0.5 rounded-lg text-[10.5px] font-bold bg-[#FBBF24]/12 text-[#FBBF24] border border-[#FBBF24]/35">
                                  {isKn ? "ಕಡಿಮೆ ದಾಸ್ತಾನು" : "Low Stock"}
                                </span>
                              ) : (
                                <span className="inline-flex items-center gap-1 px-2.5 py-0.5 rounded-lg text-[10.5px] font-bold bg-[#6EE7B7]/12 text-[#6EE7B7] border border-[#6EE7B7]/35">
                                  {isKn ? "ಲಭ್ಯವಿದೆ" : "In Stock"}
                                </span>
                              )}
                            </td>

                            <td className="px-4 sm:px-6 py-3 text-right whitespace-nowrap">
                              <div className="inline-flex items-center justify-end gap-1">
                                <button
                                  type="button"
                                  onClick={() => setSelectedProductForStickers(p)}
                                  title="Generate & Print Barcode / Price Sticker"
                                  aria-label={`Print barcode stickers for ${p.name}`}
                                  className="p-1.5 rounded-lg text-[#6EE7B7]/85 hover:text-[#6EE7B7] hover:bg-[#5EEAD4]/10 transition-colors"
                                >
                                  <Tag className="w-3.5 h-3.5" />
                                </button>
                                <button
                                  type="button"
                                  onClick={() => openEditModal(p)}
                                  title="Edit Product & Pricing"
                                  aria-label={`Edit ${p.name}`}
                                  className="p-1.5 rounded-lg text-[#A1AEBB] hover:text-[#7DD3FC] hover:bg-[#7DD3FC]/10 transition-colors"
                                >
                                  <Pencil className="w-3.5 h-3.5" />
                                </button>
                                <button
                                  type="button"
                                  onClick={() => {
                                    setArchiveError(null);
                                    setArchiveTarget({
                                      type: "product",
                                      id: p.id,
                                      name: p.name,
                                    });
                                  }}
                                  title="Archive Product"
                                  aria-label={`Archive ${p.name}`}
                                  className="p-1.5 rounded-lg text-[#A1AEBB]/70 hover:text-[#FB7185] hover:bg-[#FB7185]/10 transition-colors"
                                >
                                  <Archive className="w-3.5 h-3.5" />
                                </button>
                              </div>
                            </td>
                          </tr>
                        );
                      })}
                    </tbody>
                  </table>
                </div>

                {/* Mobile Product Cards (<md) */}
                <div className="block md:hidden divide-y divide-white/[0.08]">
                  {filteredProducts.map((p) => {
                    const isOut = p.current_stock <= 0;
                    const isLow = !isOut && p.current_stock <= p.reorder_threshold;
                    const marginPct =
                      p.selling_price > 0
                        ? ((p.selling_price - p.purchase_cost) / p.selling_price) * 100
                        : 0;

                    return (
                      <div key={p.id} className="p-3.5 space-y-2.5 hover:bg-white/[0.02]">
                        <div className="flex items-start justify-between gap-2">
                          <div className="min-w-0 flex-1">
                            <div className="font-bold text-sm text-[#F8FAFC]">
                              <KannadaText text={p.name} />
                            </div>
                            <div className="flex items-center gap-1.5 mt-0.5 text-[11px] text-[#A1AEBB] flex-wrap">
                              <span className="text-[#7DD3FC]">{p.category_name || "General"}</span>
                              <span>•</span>
                              <span>{p.unit}</span>
                              {p.sku && <span>• SKU: {p.sku}</span>}
                            </div>
                          </div>
                          <span
                            className={`px-2 py-0.5 rounded-full text-[10px] font-bold border shrink-0 ${
                              isOut
                                ? "bg-[#FB7185]/15 text-[#FB7185] border-[#FB7185]/35"
                                : isLow
                                ? "bg-[#FBBF24]/15 text-[#FBBF24] border-[#FBBF24]/35"
                                : "bg-[#6EE7B7]/15 text-[#6EE7B7] border-[#6EE7B7]/35"
                            }`}
                          >
                            {isOut ? "Out of Stock" : isLow ? "Low Stock" : "In Stock"}
                          </span>
                        </div>

                        <div className="grid grid-cols-2 gap-2 p-2.5 rounded-xl bg-white/[0.03] border border-white/[0.06] text-xs">
                          <div>
                            <div className="text-[10px] text-[#A1AEBB]">Selling Price</div>
                            <div className="font-mono font-extrabold text-[#6EE7B7] text-sm">
                              {formatMoney(p.selling_price)}
                            </div>
                            {p.tax_rate_percent > 0 && (
                              <div className="text-[9.5px] text-[#A1AEBB]">GST {p.tax_rate_percent}%</div>
                            )}
                          </div>
                          <div className="text-right">
                            <div className="text-[10px] text-[#A1AEBB]">Current Stock</div>
                            <div
                              className={`font-mono font-bold text-sm ${
                                isOut ? "text-[#FB7185]" : isLow ? "text-[#FBBF24]" : "text-[#F8FAFC]"
                              }`}
                            >
                              {p.current_stock} {p.unit}
                            </div>
                            <div className="text-[9.5px] text-[#A1AEBB]">
                              Cost: {formatMoney(p.purchase_cost)} ({marginPct.toFixed(0)}% mrg)
                            </div>
                          </div>
                        </div>

                        <div className="flex items-center justify-between pt-1">
                          <span className="text-[10px] font-mono text-[#A1AEBB]">
                            {p.barcode ? `Barcode: ${p.barcode}` : "No barcode"}
                          </span>
                          <div className="flex items-center gap-1.5">
                            <button
                              type="button"
                              onClick={() => setSelectedProductForStickers(p)}
                              title="Print Barcode Tag"
                              className="px-2.5 py-1.5 rounded-lg text-xs font-semibold bg-white/[0.05] border border-white/10 text-[#6EE7B7] hover:bg-[#5EEAD4]/10 flex items-center gap-1 active:scale-95"
                            >
                              <Tag className="w-3.5 h-3.5" />
                              <span>Tag</span>
                            </button>
                            <button
                              type="button"
                              onClick={() => openEditModal(p)}
                              title="Edit Product"
                              className="px-2.5 py-1.5 rounded-lg text-xs font-semibold bg-white/[0.05] border border-white/10 text-[#7DD3FC] hover:bg-[#7DD3FC]/10 flex items-center gap-1 active:scale-95"
                            >
                              <Pencil className="w-3.5 h-3.5" />
                              <span>Edit</span>
                            </button>
                            <button
                              type="button"
                              onClick={() => {
                                setArchiveError(null);
                                setArchiveTarget({
                                  type: "product",
                                  id: p.id,
                                  name: p.name,
                                });
                              }}
                              title="Archive"
                              className="p-1.5 rounded-lg text-[#FB7185] hover:bg-[#FB7185]/10 active:scale-95"
                            >
                              <Archive className="w-3.5 h-3.5" />
                            </button>
                          </div>
                        </div>
                      </div>
                    );
                  })}
                </div>
              </>
            )
          ) : /* Categories & Aisles Ledger View */
          filteredCategories.length === 0 ? (
            <div className="py-12 px-6 flex flex-col items-center justify-center text-center">
              <div className="w-11 h-11 rounded-full bg-white/[0.04] border border-[#5EEAD4]/35 flex items-center justify-center text-[#6EE7B7] mb-3">
                <Layers className="w-5 h-5" />
              </div>
              <h3 className="text-sm font-bold text-[#F8FAFC]">
                {search.trim() ? "No Categories Match Search" : "No Categories Created Yet"}
              </h3>
              <p className="text-xs text-[#A1AEBB] max-w-md mt-1.5">
                Group SKUs by store aisle, shelf, or category to streamline POS browsing and category profit reports.
              </p>
              <button
                type="button"
                onClick={openCategoryCreateModal}
                className="liquid-btn-primary px-4 py-2 rounded-xl text-xs font-bold flex items-center gap-1.5 mt-4"
              >
                <FolderPlus className="w-3.5 h-3.5" />
                <span>Create First Category</span>
              </button>
            </div>
          ) : (
            <>
              {/* Desktop Categories Table (>=md) */}
              <div className="hidden md:block overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead className="bg-[#080B10]/35 border-b border-white/[0.08] text-[10.5px] text-[#A1AEBB] font-semibold uppercase tracking-[0.1em]">
                  <tr>
                    <th className="px-5 sm:px-7 py-3">Store Aisle / Section</th>
                    <th className="px-4 py-3">Category Name</th>
                    <th className="px-4 py-3">Notes / Description</th>
                    <th className="px-4 py-3 text-right">Linked SKUs</th>
                    <th className="px-4 py-3 text-right">Units On Shelf</th>
                    <th className="px-4 py-3 text-right">Stock Valuation</th>
                    <th className="px-5 sm:px-7 py-3 text-right">Actions</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-white/[0.06]">
                  {filteredCategories.map((c) => {
                    const stats = categoryStats.get(c.id);
                    const skuCount = stats?.skuCount ?? (c.product_count || 0);
                    return (
                      <tr
                        key={c.id}
                        className="border-l-2 border-l-transparent hover:border-l-[#5EEAD4]/75 hover:bg-white/[0.025] transition-all"
                      >
                        <td className="px-5 sm:px-7 py-3 whitespace-nowrap">
                          <span className="inline-flex items-center px-2.5 py-0.5 rounded-lg text-[10.5px] font-semibold bg-[#7DD3FC]/12 text-[#7DD3FC] border border-[#7DD3FC]/30">
                            <KannadaText text={c.section_name || "General"} />
                          </span>
                        </td>
                        <td className="px-4 py-3 font-semibold text-[#F8FAFC] text-[13px]">
                          <KannadaText text={c.name} />
                        </td>
                        <td className="px-4 py-3 text-[#A1AEBB] max-w-xs truncate">
                          {c.description || "—"}
                        </td>
                        <td className="px-4 py-3 text-right font-mono font-bold text-[#F8FAFC] tabular-nums">
                          {skuCount}
                        </td>
                        <td className="px-4 py-3 text-right font-mono text-[#A1AEBB] tabular-nums">
                          {(stats?.totalUnits || 0).toLocaleString("en-IN", {
                            maximumFractionDigits: 1,
                          })}
                        </td>
                        <td className="px-4 py-3 text-right font-mono font-semibold text-[#6EE7B7] tabular-nums">
                          {formatMoney(stats?.costValue || 0)}
                        </td>
                        <td className="px-5 sm:px-7 py-3 text-right whitespace-nowrap">
                          <div className="inline-flex items-center justify-end gap-1.5">
                            <button
                              type="button"
                              onClick={() => {
                                setSelectedCategory(c.id);
                                setActiveTab("CATALOGUE");
                              }}
                              className="liquid-btn-secondary px-2.5 py-1 rounded-lg text-[11px] font-semibold text-[#7DD3FC]"
                            >
                              View SKUs
                            </button>
                            <button
                              type="button"
                              onClick={() => openCategoryEditModal(c)}
                              title="Edit Category"
                              aria-label={`Edit category ${c.name}`}
                              className="p-1.5 rounded-lg text-[#A1AEBB] hover:text-[#7DD3FC] hover:bg-[#7DD3FC]/10 transition-colors"
                            >
                              <Pencil className="w-3.5 h-3.5" />
                            </button>
                            <button
                              type="button"
                              onClick={() => {
                                setArchiveError(null);
                                setArchiveTarget({
                                  type: "category",
                                  id: c.id,
                                  name: c.name,
                                });
                              }}
                              title="Archive Category"
                              aria-label={`Archive category ${c.name}`}
                              className="p-1.5 rounded-lg text-[#A1AEBB]/70 hover:text-[#FB7185] hover:bg-[#FB7185]/10 transition-colors"
                            >
                              <Archive className="w-3.5 h-3.5" />
                            </button>
                          </div>
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>

            {/* Mobile Categories Cards (<md) */}
            <div className="block md:hidden divide-y divide-white/[0.08]">
              {filteredCategories.map((c) => {
                const stats = categoryStats.get(c.id);
                const skuCount = stats?.skuCount ?? (c.product_count || 0);

                return (
                  <div key={c.id} className="p-3.5 space-y-2.5 hover:bg-white/[0.02]">
                    <div className="flex items-start justify-between gap-2">
                      <div className="min-w-0 flex-1">
                        <div className="font-bold text-sm text-[#F8FAFC]">
                          <KannadaText text={c.name} />
                        </div>
                        {c.description && (
                          <p className="text-[11px] text-[#A1AEBB] mt-0.5 truncate">
                            {c.description}
                          </p>
                        )}
                      </div>
                      <span className="inline-flex items-center px-2 py-0.5 rounded-lg text-[10px] font-semibold bg-[#7DD3FC]/15 text-[#7DD3FC] border border-[#7DD3FC]/30 shrink-0">
                        <KannadaText text={c.section_name || "General"} />
                      </span>
                    </div>

                    <div className="grid grid-cols-3 gap-2 p-2 rounded-xl bg-white/[0.03] border border-white/[0.06] text-center text-xs">
                      <div>
                        <div className="text-[10px] text-[#A1AEBB]">SKUs</div>
                        <div className="font-mono font-bold text-sm text-[#F8FAFC]">{skuCount}</div>
                      </div>
                      <div>
                        <div className="text-[10px] text-[#A1AEBB]">Units</div>
                        <div className="font-mono font-bold text-sm text-[#6EE7B7]">{stats?.totalUnits ?? 0}</div>
                      </div>
                      <div>
                        <div className="text-[10px] text-[#A1AEBB]">Valuation</div>
                        <div className="font-mono font-bold text-xs text-[#F8FAFC]">{formatMoney(stats?.costValue ?? 0)}</div>
                      </div>
                    </div>

                    <div className="flex items-center justify-end gap-1.5 pt-1">
                      <button
                        type="button"
                        onClick={() => {
                          setSelectedCategory(c.id);
                          setActiveTab("CATALOGUE");
                        }}
                        className="px-2.5 py-1.5 rounded-lg text-xs font-semibold bg-white/[0.05] border border-white/10 text-[#7DD3FC] hover:bg-[#7DD3FC]/10 flex items-center gap-1 active:scale-95"
                      >
                        <span>View SKUs</span>
                      </button>
                      <button
                        type="button"
                        onClick={() => openCategoryEditModal(c)}
                        className="px-2.5 py-1.5 rounded-lg text-xs font-semibold bg-white/[0.05] border border-white/10 text-[#F8FAFC] hover:bg-white/10 flex items-center gap-1 active:scale-95"
                      >
                        <Pencil className="w-3.5 h-3.5" />
                        <span>Edit</span>
                      </button>
                      <button
                        type="button"
                        onClick={() => {
                          setArchiveError(null);
                          setArchiveTarget({
                            type: "category",
                            id: c.id,
                            name: c.name,
                          });
                        }}
                        className="p-1.5 rounded-lg text-[#FB7185] hover:bg-[#FB7185]/10 active:scale-95"
                      >
                        <Archive className="w-3.5 h-3.5" />
                      </button>
                    </div>
                  </div>
                );
              })}
            </div>
          </>
        )}
        </div>
      </div>

      <ProductCreateModal
        isOpen={isCreateModalOpen}
        categories={categories}
        tData={tData}
        name={newProdName}
        setName={setNewProdName}
        sku={newProdSku}
        setSku={setNewProdSku}
        barcode={newProdBarcode}
        setBarcode={setNewProdBarcode}
        categoryId={newProdCategory}
        setCategoryId={setNewProdCategory}
        unit={newProdUnit}
        setUnit={setNewProdUnit}
        cost={newProdCost}
        setCost={setNewProdCost}
        price={newProdPrice}
        setPrice={setNewProdPrice}
        stock={newProdStock}
        setStock={setNewProdStock}
        threshold={newProdThreshold}
        setThreshold={setNewProdThreshold}
        tax={newProdTax}
        setTax={setNewProdTax}
        marginPreview={marginPreviewCreate}
        submitting={createSubmitting}
        error={modalError}
        onOpenQuickCategory={openCategoryCreateModal}
        onSubmit={handleCreateProduct}
        onClose={() => setIsCreateModalOpen(false)}
      />

      <ProductEditModal
        isOpen={isEditModalOpen}
        editingProduct={editingProduct}
        categories={categories}
        tData={tData}
        name={editProdName}
        setName={setEditProdName}
        sku={editProdSku}
        setSku={setEditProdSku}
        barcode={editProdBarcode}
        setBarcode={setEditProdBarcode}
        categoryId={editProdCategory}
        setCategoryId={setEditProdCategory}
        unit={editProdUnit}
        setUnit={setEditProdUnit}
        cost={editProdCost}
        setCost={setEditProdCost}
        price={editProdPrice}
        setPrice={setEditProdPrice}
        threshold={editProdThreshold}
        setThreshold={setEditProdThreshold}
        tax={editProdTax}
        setTax={setEditProdTax}
        submitting={editSubmitting}
        error={editModalError}
        onOpenQuickCategory={openCategoryCreateModal}
        onSubmit={handleUpdateProduct}
        onClose={() => {
          setIsEditModalOpen(false);
          setEditingProduct(null);
        }}
      />

      <ProductCsvImportModal
        isOpen={isImportModalOpen}
        isKn={isKn}
        previewResult={previewResult}
        importing={importing}
        importError={importError}
        importSuccessResult={importSuccessResult}
        onPreviewCsv={handlePreviewCSV}
        onExecuteImport={handleExecuteImport}
        onDoneSuccess={() => {
          setIsImportModalOpen(false);
          setImportSuccessResult(null);
        }}
        onClose={() => {
          setIsImportModalOpen(false);
          setPreviewResult(null);
          setImportSuccessResult(null);
          setImportError(null);
        }}
      />

      <CategoryFormModal
        isOpen={isCategoryModalOpen}
        editingCategory={editingCategory}
        catName={catName}
        setCatName={setCatName}
        catSection={catSection}
        setCatSection={setCatSection}
        catDesc={catDesc}
        setCatDesc={setCatDesc}
        submitting={catModalSubmitting}
        error={catModalError}
        onSubmit={handleSaveCategory}
        onClose={() => setIsCategoryModalOpen(false)}
      />

      <ArchiveConfirmModal
        target={archiveTarget}
        archiving={archiving}
        error={archiveError}
        onConfirm={handleConfirmArchive}
        onClose={() => setArchiveTarget(null)}
      />

      {/* Barcode & Price Tag Generator Modal (Portalled) */}
      {selectedProductForStickers && (
        <BarcodeStickerModal
          product={selectedProductForStickers}
          onClose={() => setSelectedProductForStickers(null)}
        />
      )}

      {/* Live Camera Barcode Scanner to Find Product (Portalled) */}
      {showCameraScanner && (
        <CameraBarcodeScannerModal
          products={products}
          title="Scan Product to Locate in Catalogue"
          autoAddToCart={false}
          onProductScanned={(p) => {
            setActiveTab("CATALOGUE");
            setSearch(p.name);
            setShowCameraScanner(false);
          }}
          onClose={() => setShowCameraScanner(false)}
        />
      )}
    </div>
  );
};
