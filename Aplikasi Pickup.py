import streamlit as st
import pandas as pd
from datetime import datetime
import mysql.connector
from mysql.connector import Error
import io
import time

# ====================================================================
# 1. MANAGEMENT DATABASE (MYSQL MIGRATION)
# ====================================================================

def get_connection():
    """Mengaktifkan jembatan kode Python menuju ke Server Database MySQL XAMPP"""
    return mysql.connector.connect(
        host="localhost",      
        user="root",          
        password="",          
        database="db_pickup"  
    )

def init_db_mysql():
    """Membuat tabel dan memperbarui kolom baru 'pending' otomatis di MySQL jika belum ada"""
    try:
        conn = get_connection()
        cursor = conn.cursor()
        
        # 1. Bikin tabel dasar jika belum ada
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS data_pickup (
                id INT AUTO_INCREMENT PRIMARY KEY,
                tanggal DATE NOT NULL,
                bulan VARCHAR(20) NOT NULL,
                petugas VARCHAR(100) NOT NULL,
                customer VARCHAR(150) NOT NULL,
                qty INT NOT NULL DEFAULT 0,
                remark VARCHAR(255),
                waktu_input TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)
        
        # 2. OTOMATISASI STRUKTUR: Cek apakah kolom 'pending' sudah ada di phpMyAdmin
        cursor.execute("SHOW COLUMNS FROM data_pickup LIKE 'pending'")
        hasil_kolom = cursor.fetchone()
        
        if not hasil_kolom:
            cursor.execute("ALTER TABLE data_pickup ADD COLUMN pending VARCHAR(255) NOT NULL DEFAULT '' AFTER remark")
            print("Kolom 'pending' teks bebas berhasil ditambahkan ke MySQL otomatis!")
            
        conn.commit()
        cursor.close()
        conn.close()
    except Error as e:
        st.error(f"Gagal menghubungkan atau memperbarui MySQL Server: {e}")

def simpan_ke_db(df_data, nama_petugas, bulan_pilihan, rentang_tanggal):
    """Menyimpan data dari tabel editor termasuk isi teks Pending bebas ke database MySQL"""
    if df_data.empty:
        return False

    try:
        conn = get_connection()
        cursor = conn.cursor()

        tgl_mulai = rentang_tanggal[0].strftime("%Y-%m-%d")
        waktu_sekarang = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

        # Hapus data lama hari ini agar tidak duplikat saat overwrite/edit
        query_delete = """
            DELETE FROM data_pickup 
            WHERE petugas = %s AND bulan = %s AND tanggal = %s
        """
        cursor.execute(query_delete, (nama_petugas, bulan_pilihan, tgl_mulai))

        for _, row in df_data.iterrows():
            cust_name = row.get("Nama Customer", "")
            if pd.isna(cust_name) or str(cust_name).strip() == "":
                continue

            qty_val = row.get("Qty", 0)
            qty_val = int(qty_val) if not pd.isna(qty_val) and qty_val != "" else 0

            remark_val = row.get("Remark", "")
            if pd.isna(remark_val): remark_val = ""
                
            pending_val = row.get("Pending", "")
            if pd.isna(pending_val): pending_val = ""

            query_insert = """
                INSERT INTO data_pickup (tanggal, bulan, petugas, customer, qty, remark, pending, waktu_input) 
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
            """
            
            nilai_data = (
                tgl_mulai, bulan_pilihan, nama_petugas, str(cust_name),
                qty_val, str(remark_val), str(pending_val), waktu_sekarang
            )
            cursor.execute(query_insert, nilai_data)

        conn.commit()
        cursor.close()
        conn.close()
        return True
    except Exception as e:
        st.error(f"Eror Sistem Database: {e}")
        return False

def ambil_data_admin(bulan_pilihan, tanggal_pilihan):
    """Mengambil data Admin secara ketat berdasarkan TANGGAL HARIAN yang dipilih"""
    try:
        conn = get_connection()
        query = """
            SELECT 
                id AS 'ID',
                tanggal AS 'Tanggal', 
                petugas AS 'Petugas', 
                customer AS 'Nama Customer', 
                qty AS 'Qty', 
                remark AS 'Remark', 
                pending AS 'Pending',
                waktu_input AS 'Waktu Input'
            FROM data_pickup 
            WHERE bulan = %s AND tanggal = %s
            ORDER BY id ASC
        """
        tgl_str = tanggal_pilihan.strftime("%Y-%m-%d")
        df = pd.read_sql_query(query, conn, params=(bulan_pilihan, tgl_str))
        conn.close()
        return df
    except Exception as e:
        st.error(f"Gagal menarik data admin dari MySQL: {e}")
        return pd.DataFrame()

def ambil_data_petugas(nama_petugas, bulan_pilihan, tanggal_pilihan):
    """Mengambil data spesifik milik petugas tertentu pada hari itu"""
    try:
        conn = get_connection()
        query = """
            SELECT 
                customer AS 'Nama Customer', 
                qty AS 'Qty', 
                remark AS 'Remark',
                pending AS 'Pending'
            FROM data_pickup 
            WHERE petugas = %s AND bulan = %s AND tanggal = %s
        """
        tgl_str = tanggal_pilihan.strftime("%Y-%m-%d")
        df = pd.read_sql_query(query, conn, params=(nama_petugas, bulan_pilihan, tgl_str))
        conn.close()
        return df
    except Exception as e:
        st.error(f"Gagal menarik data petugas dari MySQL: {e}")
        return pd.DataFrame()

def hapus_data_by_id(id_data):
    """Menghapus satu baris data di MySQL berdasarkan nomor ID unik KTP-nya"""
    try:
        conn = get_connection()
        cursor = conn.cursor()
        
        query_cek = "SELECT id FROM data_pickup WHERE id = %s"
        cursor.execute(query_cek, (id_data,))
        if cursor.fetchone() is None:
            cursor.close()
            conn.close()
            return False, "ID Data tidak ditemukan di database!"
            
        query_hapus = "DELETE FROM data_pickup WHERE id = %s"
        cursor.execute(query_hapus, (id_data,))
        conn.commit()
        cursor.close()
        conn.close()
        return True, f"Sukses! Data dengan ID {id_data} berhasil dihapus permanen."
    except Exception as e:
        return False, f"Eror Sistem Hapus: {e}"

# Jalankan sinkronisasi tabel & kolom di awal program
init_db_mysql()

# ====================================================================
# 2. KONFIGURASI HALAMAN & AUTHENTICATION (REVISI TAMBAH USER ADMIN)
# ====================================================================
st.set_page_config(page_title="Aplikasi Input Data Pickup", page_icon="🚚", layout="wide")

USER_CREDENTIALS = {
    # --- AKUN-AKUN ADMIN KANTOR PUSAT ---
    "admin": {"password": "admin123", "role": "admin"},
    "admin2": {"password": "admin456", "role": "admin"}, # TAMBAHAN USER ADMIN BARU
    "admin3": {"password": "admin789", "role": "admin"}, # TAMBAHAN USER ADMIN BARU
    
    # --- AKUN-AKUN PETUGAS LAPANGAN ---
    "asep1": {"password": "asep123", "role": "petugas"},
    "urip2": {"password": "urip123", "role": "petugas"},
    "jono3": {"password": "jono123", "role": "petugas"},
    "opik4": {"password": "opik123", "role": "petugas"},
    "tyo5": {"password": "tyo123", "role": "petugas"},
    "sobarna6": {"password": "sobarna123", "role": "petugas"},
    "rahman7": {"password": "rahman123", "role": "petugas"},
    "tabroni8": {"password": "tabroni123", "role": "petugas"},
    "william9": {"password": "william123", "role": "petugas"},
    "didin10": {"password": "didin123", "role": "petugas"}
}

if 'logged_in' not in st.session_state: st.session_state['logged_in'] = False
if 'username' not in st.session_state: st.session_state['username'] = ""
if 'role' not in st.session_state: st.session_state['role'] = ""

if not st.session_state['logged_in']:
    st.subheader("🔒 Login Petugas Pickup")
    username_input = st.text_input("Username / Nama Pengguna")
    password_input = st.text_input("Password", type="password")
    
    if st.button("Login", type="primary"):
        if username_input in USER_CREDENTIALS and USER_CREDENTIALS[username_input]["password"] == password_input:
            st.session_state['logged_in'] = True
            st.session_state['username'] = username_input
            st.session_state['role'] = USER_CREDENTIALS[username_input]["role"]
            st.rerun()
        else:
            st.error("Username atau Password salah!")

# ====================================================================
# 3. INTERFACE CORE SYSTEM
# ====================================================================
else:
    col_header, col_logout = st.columns([6, 1])
    with col_header:
        st.title("🚚 Aplikasi Input Data Pickup")
    with col_logout:
        if st.button("Logout 🚪", use_container_width=True):
            st.session_state['logged_in'] = False
            st.session_state['username'] = ""
            st.session_state['role'] = ""
            st.rerun()
            
    st.write(f"Selamat datang, *{st.session_state['username'].upper()}* ({st.session_state['role'].upper()})")
    st.markdown("---")

    daftar_bulan = ["Januari", "Februari", "Maret", "April", "Mei", "Juni", "Juli", "Agustus", "September", "Oktober", "November", "Desember"]
    
    col_filter1, col_filter2 = st.columns(2)
    with col_filter1:
        bulan_pilihan = st.selectbox("Pilih Bulan Berjalan:", daftar_bulan, index=datetime.now().month - 1)
    with col_filter2:
        rentang_tanggal = st.date_input("Pilih Tanggal Kerja:", [datetime.now()])

    if not isinstance(rentang_tanggal, (list, tuple)):
        rentang_tanggal = [rentang_tanggal]
        
    tanggal_aktif = rentang_tanggal[0]

    # --- MODE USER INTERFACE PETUGAS LAPANGAN ---
    if st.session_state['role'] == 'petugas':
        st.subheader(f"📝 Formulir Input Data - Tanggal: {tanggal_aktif.strftime('%d-%m-%Y')}")

        data_lama = ambil_data_petugas(st.session_state['username'], bulan_pilihan, tanggal_aktif)
        
        if data_lama.empty:
            df_awal = pd.DataFrame([{"Nama Customer": "", "Qty": 0, "Remark": "", "Pending": ""}], dtype=object)
        else:
            df_awal = data_lama

        tabel_diedit = st.data_editor(
            df_awal,
            num_rows="dynamic",
            use_container_width=True,
            column_config={
                "Qty": st.column_config.NumberColumn("Qty (Jumlah)", min_value=0, step=1, default=0),
                "Nama Customer": st.column_config.TextColumn("Nama Customer"),
                "Remark": st.column_config.TextColumn("Remark (Keterangan)"),
                "Pending": st.column_config.TextColumn("Pending (Isi No/Resi Bebas)", default="")
            }
        )
        
        total_qty = int(tabel_diedit['Qty'].sum())
        st.info(f"📊 TOTAL REKAP BOX SEMENTARA ANDA HARI INI ({tanggal_aktif.strftime('%d-%m-%Y')}): {total_qty} Box")
        
        if st.button("💾 Simpan Permanen ke Database Pusat", type="primary", use_container_width=True):
            sukses = simpan_ke_db(tabel_diedit, st.session_state['username'], bulan_pilihan, rentang_tanggal)
            if sukses:
                st.success("✅ Sukses! Data Anda telah dikunci.")
                time.sleep(1.5)
                st.rerun()
            else:
                st.warning("⚠️ Gagal menyimpan, pastikan nama customer terisi.")

    # --- MODE INTERFACE MONITORING ADMIN ---
    elif st.session_state['role'] == 'admin':
        st.subheader(f"📋 Monitor Real-Time Kantor - Tanggal: {tanggal_aktif.strftime('%d-%m-%Y')} ({bulan_pilihan})")
        
        df_admin = ambil_data_admin(bulan_pilihan, tanggal_aktif)
        
        if df_admin.empty:
            st.warning(f"Belum ada kiriman data dari petugas lapangan untuk tanggal {tanggal_aktif.strftime('%d-%m-%Y')}.")
        else:
            total_box = df_admin['Qty'].sum()
            total_petugas_aktif = df_admin['Petugas'].nunique()
            
            col_m1, col_m2 = st.columns(2)
            with col_m1: st.metric(f"Total Box Masuk (Hari Ini)", f"{total_box} Box")
            with col_m2: st.metric("Petugas Hubungan Hari Ini", f"{total_petugas_aktif} Orang")
            
            st.markdown("### 📜 Rincian Log Data Masuk Sesuai Tanggal Terpilih")
            st.dataframe(df_admin, use_container_width=True, hide_index=True)
            
            # PANEL PENGHAPUSAN DATA KHUSUS ADMIN
            st.markdown("---")
            st.markdown("### 🗑️ Panel Pembatalan / Hapus Salah Input Data")
            col_del_id, col_del_btn = st.columns([1, 3])
            with col_del_id:
                id_target = st.number_input("Masukkan ID Target:", min_value=1, step=1, value=1, key="id_hapus_admin")
            with col_del_btn:
                st.write(""); st.write("") 
                tombol_hapus = st.button("❌ Hapus Data Permanen", type="secondary", use_container_width=True)
                
            if tombol_hapus:
                berhasil, pesan = hapus_data_by_id(int(id_target))
                if berhasil:
                    st.success(pesan); time.sleep(1.5); st.rerun()
                else:
                    st.error(pesan)
            
            st.markdown("---")
            st.markdown("### 📥 Menu Download Excel Khusus Harian")
            buffer = io.BytesIO()
            with pd.ExcelWriter(buffer, engine='openpyxl') as writer:
                df_excel = df_admin.drop(columns=['ID'])
                df_excel.to_excel(writer, index=False, sheet_name=f"Rekap_{tanggal_aktif.strftime('%d_%m')}")
            
            st.download_button(
                label=f"📥 Download File Excel (Khusus Tanggal {tanggal_aktif.strftime('%d-%m-%Y')})",
                data=buffer.getvalue(),
                file_name=f"REKAP_PICKUP_TGL_{tanggal_aktif.strftime('%d_%m_%Y')}.xlsx",
                mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                use_container_width=True
  )
