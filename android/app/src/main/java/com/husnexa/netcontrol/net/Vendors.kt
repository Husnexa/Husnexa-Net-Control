package com.husnexa.netcontrol.net

import com.husnexa.netcontrol.data.Store

/** MAC prefix -> maker. Same table the desktop app ships. */
object Vendors {
    private val TABLE: Map<String, String> = """
00:1A:2B=Ayecom;00:50:56=VMware;08:00:27=VirtualBox;00:15:5D=Hyper-V;D8:BB:C1=MSI;18:31:BF=ASUS;B0:6E:BF=ASUS;
3C:7C:3F=ASUS;54:04:A6=ASUS;00:E0:4C=Realtek;70:85:C2=ASRock;A4:BB:6D=Dell;F8:B1:56=Dell;D4:BE:D9=Dell;
D8:9E:F3=Dell;3C:52:82=HP;94:57:A5=HP;48:2A:E3=Lenovo;8C:16:45=Lenovo;68:F7:28=Lenovo;00:1B:21=Intel;
34:13:E8=Intel;80:86:F2=Intel;AC:D1:B8=Intel;DC:A6:32=Raspberry Pi;B8:27:EB=Raspberry Pi;
00:E0:FC=Huawei;04:F9:38=Huawei;20:08:ED=Huawei;24:69:A5=Huawei;28:6E:D4=Huawei;48:46:FB=Huawei;70:72:3C=Huawei;
88:28:B3=Huawei;AC:85:3D=Huawei;C8:D1:5E=Huawei;E0:24:7F=Huawei;F4:55:9C=Huawei;00:0A:C2=FiberHome;
24:69:68=TP-Link;50:C7:BF=TP-Link;60:E3:27=TP-Link;98:DA:C4=TP-Link;B0:95:75=TP-Link;C0:25:E9=TP-Link;
D8:07:B6=TP-Link;E8:48:B8=TP-Link;C8:3A:35=Tenda;D8:32:14=Tenda;CC:2D:E0=MikroTik;4C:5E:0C=MikroTik;
00:CD:FE=Apple;14:7D:DA=Apple;28:CF:E9=Apple;3C:22:FB=Apple;40:CB:C0=Apple;60:03:08=Apple;70:56:81=Apple;
88:66:5A=Apple;A4:83:E7=Apple;AC:BC:32=Apple;D0:81:7A=Apple;F0:18:98=Apple;
00:16:32=Samsung;08:D4:2B=Samsung;14:49:E0=Samsung;24:4B:81=Samsung;34:23:BA=Samsung;50:01:BB=Samsung;
6C:F3:73=Samsung;84:25:DB=Samsung;98:52:B1=Samsung;BC:14:85=Samsung;CC:07:AB=Samsung;F4:42:8F=Samsung;
04:D1:3A=Xiaomi;14:F6:5A=Xiaomi;28:6C:07=Xiaomi;34:CE:00=Xiaomi;50:64:2B=Xiaomi;64:CC:2E=Xiaomi;
7C:1D:D9=Xiaomi;8C:BE:BE=Xiaomi;98:FA:E3=Xiaomi;AC:C1:EE=Xiaomi;F8:A4:5F=Xiaomi;
2C:5B:B8=Oppo;A4:3B:FA=Oppo;E4:47:90=Oppo;90:17:AC=Vivo;C8:58:C0=Vivo;A0:91:A2=OnePlus;C0:EE:FB=OnePlus;
94:65:2D=OnePlus;2C:D0:66=Transsion (Infinix/Tecno);48:79:4D=Transsion (Infinix/Tecno);
88:C3:97=Transsion (Infinix/Tecno);B4:A5:AC=Realme
""".replace("\n", "").split(";").mapNotNull { e ->
        val i = e.indexOf('=')
        if (i <= 0) null else e.substring(0, i).trim() to e.substring(i + 1).trim()
    }.toMap()

    /** Android and iOS set the "locally administered" bit on private (random) MACs. */
    fun isRandomized(mac: String): Boolean {
        val first = mac.replace("-", ":").split(":").firstOrNull() ?: return false
        return first.length >= 2 && first[1].uppercaseChar() in setOf('2', '6', 'A', 'E')
    }

    fun lookup(mac: String, store: Store, allowOnline: Boolean = true): String {
        if (mac.isBlank()) return "-"
        val norm = mac.replace("-", ":").uppercase()
        val prefix = norm.take(8)
        TABLE[prefix]?.let { return it }
        if (isRandomized(norm)) return "Mobile (Private MAC)"
        val cache = store.ouiCache()
        cache[prefix]?.let { return it }
        if (allowOnline) {
            try {
                val r = Http.request("https://api.macvendors.com/$norm", headers = mapOf("User-Agent" to "NetControl/1.0"), timeoutMs = 1500)
                val v = r.body.trim()
                if (r.code == 200 && v.isNotEmpty() && !v.contains("errors", true) && v.length < 60) {
                    cache[prefix] = v
                    store.saveOuiCache(cache)
                    return v
                }
            } catch (_: Exception) {
            }
        }
        return "Unknown Vendor"
    }
}
