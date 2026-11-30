import { createContext, useContext, useEffect, useState, type ReactNode } from "react";

export type Locale = "zh" | "en";

export interface ItemTitleInput {
  color?: string;
  subcategory?: string;
  category?: string;
  brand?: string;
}

export interface ItemLocationInput {
  campus?: string;
  place?: string;
  floor?: string;
}

interface I18nContextValue {
  locale: Locale;
  setLocale: (next: Locale) => void;
  toggleLocale: () => void;
  t: (zh: string, en: string) => string;
  campusLabel: (raw?: string) => string;
  categoryLabel: (raw?: string) => string;
  subcategoryLabel: (raw?: string) => string;
  colorLabel: (raw?: string) => string;
  placeLabel: (raw?: string) => string;
  floorLabel: (raw?: string) => string;
  statusLabel: (raw?: string) => string;
  itemTitle: (item?: ItemTitleInput | null) => string;
  itemLocation: (loc?: ItemLocationInput | null) => string;
}

const STORAGE_KEY = "liyuan_locale";

const CAMPUS_EN: Record<string, string> = {
  全部: "All Campuses",
  粤海校区: "Yuehai Campus",
  丽湖校区: "Lihu Campus",
};

const CATEGORY_EN: Record<string, string> = {
  全部: "All",
  电子产品: "Electronics",
  数码产品: "Electronics",
  证件卡类: "ID & Cards",
  证件卡片: "ID & Cards",
  卡证: "ID & Cards",
  生活用品: "Daily Items",
  日用品: "Daily Items",
  箱包钥匙: "Bags & Keys",
  箱包: "Bags",
  钥匙: "Keys",
  学习用品: "Books & Study",
  书籍文具: "Books & Stationery",
  服饰配饰: "Apparel & Glasses",
  衣物饰品: "Apparel",
  个人配饰: "Accessories",
  体育用品: "Sports",
  运动器材: "Sports Gear",
  其他物品: "Other",
  其他: "Other",
};

const SUBCATEGORY_EN: Record<string, string> = {
  // 电子产品
  手机: "Phone",
  智能手机: "Smartphone",
  耳机: "Earbuds",
  无线耳机: "Wireless Earbuds",
  蓝牙耳机: "Bluetooth Earbuds",
  头戴式耳机: "Headphones",
  笔记本电脑: "Laptop",
  电脑: "Laptop",
  平板电脑: "Tablet",
  平板: "Tablet",
  数据线: "Cable",
  充电线: "Charging Cable",
  充电器: "Charger",
  充电宝: "Power Bank",
  移动电源: "Power Bank",
  智能手表: "Smartwatch",
  智能手环: "Fitness Band",
  U盘: "USB Drive",
  u盘: "USB Drive",
  移动硬盘: "External Drive",
  电子阅读器: "E-Reader",
  相机: "Camera",
  鼠标: "Mouse",
  键盘: "Keyboard",
  // 学习用品
  教材: "Textbook",
  课本: "Textbook",
  书籍: "Book",
  纸质笔记本: "Notebook",
  笔记本: "Notebook",
  笔: "Pen",
  笔袋: "Pencil Case",
  文具盒: "Pencil Case",
  计算器: "Calculator",
  文具: "Stationery",
  // 生活用品
  水杯: "Bottle",
  保温杯: "Thermos",
  水壶: "Water Bottle",
  眼镜: "Glasses",
  太阳镜: "Sunglasses",
  墨镜: "Sunglasses",
  手表: "Watch",
  雨伞: "Umbrella",
  折叠伞: "Folding Umbrella",
  晴雨伞: "Umbrella",
  钥匙: "Keys",
  钥匙串: "Keychain",
  门禁卡: "Access Card",
  日用品: "Daily Item",
  // 衣物饰品
  外套: "Jacket",
  卫衣: "Hoodie",
  衣服: "Clothing",
  帽子: "Hat",
  围巾: "Scarf",
  手套: "Gloves",
  鞋: "Shoes",
  饰品: "Accessory",
  项链: "Necklace",
  手链: "Bracelet",
  戒指: "Ring",
  // 证件卡片
  校园卡: "Campus Card",
  饭卡: "Campus Card",
  一卡通: "Campus Card",
  身份证: "ID Card",
  学生证: "Student ID",
  银行卡: "Bank Card",
  交通卡: "Transit Card",
  深圳通: "Shenzhen Tong Card",
  护照: "Passport",
  其他证件: "ID / Document",
  // 体育用品
  球类: "Sports Ball",
  篮球: "Basketball",
  足球: "Soccer Ball",
  羽毛球拍: "Badminton Racket",
  球拍: "Racket",
  运动配件: "Sports Gear",
  // 箱包
  背包: "Backpack",
  双肩包: "Backpack",
  双肩背包: "Backpack",
  书包: "Backpack",
  手提包: "Tote Bag",
  单肩包: "Shoulder Bag",
  斜挎包: "Crossbody Bag",
  钱包: "Wallet",
  卡包: "Card Holder",
  行李箱: "Suitcase",
  // 其他
  其他物品: "Other Item",
  其他: "Other Item",
};

const COLOR_EN: Record<string, string> = {
  黑色: "Black",
  黑: "Black",
  白色: "White",
  白: "White",
  蓝色: "Blue",
  蓝: "Blue",
  深蓝色: "Dark Blue",
  深蓝: "Dark Blue",
  浅蓝色: "Light Blue",
  浅蓝: "Light Blue",
  天蓝色: "Sky Blue",
  天蓝: "Sky Blue",
  藏青色: "Navy",
  藏青: "Navy",
  红色: "Red",
  红: "Red",
  酒红色: "Burgundy",
  酒红: "Burgundy",
  粉色: "Pink",
  粉红色: "Pink",
  粉: "Pink",
  灰色: "Gray",
  灰: "Gray",
  深灰色: "Dark Gray",
  深灰: "Dark Gray",
  浅灰色: "Light Gray",
  浅灰: "Light Gray",
  银色: "Silver",
  银: "Silver",
  银灰色: "Silver Gray",
  金色: "Gold",
  金: "Gold",
  玫瑰金: "Rose Gold",
  绿色: "Green",
  绿: "Green",
  墨绿色: "Dark Green",
  浅绿色: "Light Green",
  黄色: "Yellow",
  黄: "Yellow",
  橙色: "Orange",
  橘色: "Orange",
  棕色: "Brown",
  棕: "Brown",
  褐色: "Brown",
  咖啡色: "Coffee",
  卡其色: "Khaki",
  卡其: "Khaki",
  米色: "Beige",
  米白色: "Off-White",
  奶白色: "Cream",
  紫色: "Purple",
  紫: "Purple",
  青色: "Teal",
  透明: "Clear",
  透明色: "Clear",
  彩色: "Multicolor",
  多色: "Multicolor",
  花色: "Patterned",
  黑白: "Black & White",
  蓝白: "Blue & White",
};

const BUILDING_EN: Record<string, string> = {
  // 粤海校区
  汇典楼: "Huidian Bldg (North Library)",
  汇智楼: "Huizhi Bldg (South Library)",
  图书馆: "Library",
  北馆: "North Library (Huidian Bldg)",
  南馆: "South Library (Huizhi Bldg)",
  汇文楼: "Huiwen Bldg",
  汇紫楼: "Huizi Bldg",
  汇星楼: "Huixing Bldg",
  汇元楼: "Huiyuan Bldg",
  汇德楼: "Huide Bldg",
  致腾楼: "Zhiteng Bldg",
  致理楼: "Zhili Bldg",
  致信楼: "Zhixin Bldg",
  致艺楼: "Zhiyi Bldg",
  聚翰斋: "Juhan Dorm",
  乔梧阁: "Qiaowu Dorm",
  朝夕楼: "Zhaoxi Dorm",
  石头坞: "Shitouwu Student Center",
  西苑宿舍区: "West Dorm Area",
  南区宿舍: "South Dorm Area",
  食堂: "Canteen",
  听山餐厅: "Tingshan Canteen",
  凯风餐厅: "Kaifeng Canteen",
  荔山餐厅: "Lishan Canteen",
  听荔餐厅: "Tingli Canteen",
  元平体育馆: "Yuanping Gymnasium",
  田径运动场: "Track & Field Stadium",
  游泳馆: "Swimming Pool",
  元平体育场: "Yuanping Stadium",
  高尔夫球场: "Golf Course",
  小球馆: "Indoor Courts",
  文山湖: "Wenshan Lake",
  杜鹃山: "Dujuan Hill",
  时光广场: "Time Plaza",
  天人广场: "Tianren Plaza",
  校医院: "Campus Hospital",
  演会中心: "Auditorium Center",
  档案馆: "Archives Bldg",
  星空广场: "Starry Plaza",
  立德门: "Lide Gate (Main)",
  立功门: "Ligong Gate (North)",
  立言门: "Liyan Gate (South)",
  立业门: "Liye Gate (SW)",
  致远门: "Zhiyuan Gate (South Area)",
  // 丽湖校区
  启明楼: "Qiming Bldg (Central Library)",
  一期图书馆: "Phase I Library",
  四方楼: "Sifang Bldg",
  明德楼: "Mingde Bldg",
  明理楼: "Mingli Bldg",
  明律楼: "Minglv Bldg",
  守信楼: "Shouxin Bldg",
  守璞楼: "Shoupu Bldg",
  守正楼: "Shouzheng Dorm",
  风信子: "Hyacinth Dorm (Fengxinzi)",
  山楂树: "Hawthorn Dorm (Shanzhashu)",
  胡杨林: "Poplar Dorm (Huyanglin)",
  冬青树: "Holly Dorm (Dongqingshu)",
  梧桐树: "Sycamore Dorm (Wutongshu)",
  紫罗兰: "Violet Dorm (Ziluolan)",
  青冈栎: "Oak Dorm (Qinggangli)",
  采葛餐厅: "Caige Canteen",
  采薇餐厅: "Caiwei Canteen",
  伐木餐厅: "Famu Canteen",
  伐檀餐厅: "Fatan Canteen",
  至畅体育馆: "Zhichang Gymnasium",
  至快体育场: "Zhikuai Stadium",
  风雨操场: "Covered Sports Court",
  游泳池: "Swimming Pool",
  三角梅: "Bougainvillea Service Center",
  医务室: "Campus Clinic",
  文汇礼堂: "Wenhui Auditorium",
  文韬楼: "Wentao Bldg",
  至月岭: "Zhiyue Hill",
  洗星湾: "Xixing Bay",
  厚德广场: "Houde Plaza",
  进德广场: "Jinde Plaza",
  修业广场: "Xiuye Plaza",
  大沙河: "Dasha River",
  上弦桥: "Shangxian Bridge",
  下弦桥: "Xiaxian Bridge",
  和弦桥: "Hexian Bridge",
  惟新门: "Weixin Gate (Main)",
  惟文门: "Weiwen Gate (North)",
  惟理门: "Weili Gate (South)",
  惟艺门: "Weiyi Gate (East)",
  惟品门: "Weipin Gate (West)",
};

const CN_DIGITS: Record<string, string> = {
  一: "1",
  二: "2",
  两: "2",
  三: "3",
  四: "4",
  五: "5",
  六: "6",
  七: "7",
  八: "8",
  九: "9",
  十: "10",
};

const STATUS_EN: Record<string, string> = {
  open: "Open",
  returned: "Returned",
  revoked: "Revoked",
  merged: "Merged",
  pending_human_review: "Pending Staff Review",
};

const STATUS_ZH: Record<string, string> = {
  open: "待认领",
  returned: "已归还",
  revoked: "已撤销",
  merged: "已合并",
  pending_human_review: "待人工审核",
};

export function hasCJK(text?: string | null): boolean {
  return Boolean(text && /[\u4e00-\u9fff]/.test(text));
}

function translateFloorEn(raw: string): string {
  const s = raw.trim();
  if (!s) return "";
  const negMatch = s.match(/^(?:负|地下)([一二两三四五六七八九十\d]+)[楼层]?$/);
  if (negMatch) {
    const n = CN_DIGITS[negMatch[1]] || negMatch[1];
    return `B${n}`;
  }
  const posMatch = s.match(/^([一二两三四五六七八九十\d]+)[楼层]$/);
  if (posMatch) {
    const n = CN_DIGITS[posMatch[1]] || posMatch[1];
    return `${n}F`;
  }
  if (/^B\d+$/i.test(s) || /^\d+F$/i.test(s)) {
    return s.toUpperCase();
  }
  return s;
}

const I18nContext = createContext<I18nContextValue | null>(null);

export function I18nProvider({ children }: { children: ReactNode }) {
  const [locale, setLocaleState] = useState<Locale>(() => {
    try {
      const saved = window.localStorage.getItem(STORAGE_KEY);
      if (saved === "en" || saved === "zh") return saved;
    } catch {
      // ignore storage errors
    }
    return "zh";
  });

  useEffect(() => {
    try {
      window.localStorage.setItem(STORAGE_KEY, locale);
    } catch {
      // ignore
    }
    document.documentElement.lang = locale === "en" ? "en" : "zh-CN";
    document.title =
      locale === "en"
        ? "LiyuanFinder · SZU Campus Lost & Found"
        : "荔园寻物通 · 深圳大学校园失物招领";
  }, [locale]);

  const setLocale = (next: Locale) => setLocaleState(next);
  const toggleLocale = () => setLocaleState((prev) => (prev === "zh" ? "en" : "zh"));
  const t = (zh: string, en: string) => (locale === "en" ? en : zh);

  const campusLabel = (raw?: string) => {
    if (!raw) return "";
    return locale === "en" ? CAMPUS_EN[raw] || raw : raw;
  };

  const categoryLabel = (raw?: string) => {
    if (!raw) return "";
    return locale === "en" ? CATEGORY_EN[raw] || raw : raw;
  };

  const subcategoryLabel = (raw?: string) => {
    if (!raw) return "";
    if (locale !== "en") return raw;
    return SUBCATEGORY_EN[raw] || CATEGORY_EN[raw] || raw;
  };

  const colorLabel = (raw?: string) => {
    if (!raw) return "";
    if (locale !== "en") return raw;
    const trimmed = raw.trim();
    return COLOR_EN[trimmed] || COLOR_EN[trimmed.replace(/色$/, "")] || trimmed;
  };

  const placeLabel = (raw?: string) => {
    if (!raw) return "";
    if (locale !== "en") return raw;
    const trimmed = raw.trim();
    if (BUILDING_EN[trimmed]) return BUILDING_EN[trimmed];
    // 部分匹配（如“汇典楼一楼”或“汇文楼南座”）
    for (const [zh, en] of Object.entries(BUILDING_EN)) {
      if (trimmed.startsWith(zh) && trimmed.length > zh.length) {
        const rest = trimmed.slice(zh.length).trim();
        const restEn = translateFloorEn(rest);
        return restEn ? `${en} ${restEn}` : en;
      }
    }
    return trimmed;
  };

  const floorLabel = (raw?: string) => {
    if (!raw) return "";
    return locale === "en" ? translateFloorEn(raw) : raw;
  };

  const statusLabel = (raw?: string) => {
    const key = raw || "open";
    if (locale === "en") return STATUS_EN[key] || key;
    return STATUS_ZH[key] || key;
  };

  const itemTitle = (item?: ItemTitleInput | null) => {
    if (!item) return t("未分类物品", "Uncategorized Item");
    if (locale !== "en") {
      return `${item.color || ""}${item.subcategory || item.category || "未分类物品"}`;
    }
    const color = colorLabel(item.color);
    const kind =
      (item.subcategory ? subcategoryLabel(item.subcategory) : "") ||
      (item.category ? categoryLabel(item.category) : "") ||
      "Uncategorized Item";
    return [color, kind].filter(Boolean).join(" ");
  };

  const itemLocation = (loc?: ItemLocationInput | null) => {
    if (!loc) return t("地点未注明", "Location unspecified");
    const parts = [campusLabel(loc.campus), placeLabel(loc.place), floorLabel(loc.floor)].filter(
      Boolean,
    );
    if (parts.length === 0) return t("地点未注明", "Location unspecified");
    return locale === "en" ? parts.join(" · ") : parts.join(" ");
  };

  return (
    <I18nContext.Provider
      value={{
        locale,
        setLocale,
        toggleLocale,
        t,
        campusLabel,
        categoryLabel,
        subcategoryLabel,
        colorLabel,
        placeLabel,
        floorLabel,
        statusLabel,
        itemTitle,
        itemLocation,
      }}
    >
      {children}
    </I18nContext.Provider>
  );
}

export function useI18n(): I18nContextValue {
  const ctx = useContext(I18nContext);
  if (!ctx) {
    throw new Error("useI18n must be used within I18nProvider");
  }
  return ctx;
}
