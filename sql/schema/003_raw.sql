-- Raw ANFR tables, exactly as delivered: every column TEXT, decimal commas and DMS
-- coordinates untouched. Parsing happens in dbt staging models (M1).
--
-- This DDL is the single source of truth for the file layout: the loader compares
-- each file's header (lower-cased) with these columns, in order, and refuses to load
-- on any difference. Columns follow the ANFR "Description des tables" (2019-08).
--
-- Each table is list-partitioned by release_id (extract date). The loader builds a
-- standalone table per release, copies into it, checks the row count, then attaches it
-- as a partition, all in one transaction, so a release is either fully loaded or absent.
-- Dropping an old release = dropping its partitions.

-- Data zip --------------------------------------------------------------------------

create table if not exists raw.sup_support (
    release_id    date not null,
    sup_id        text,  -- support id
    sta_nm_anfr   text,  -- station id (one row per support x station)
    nat_id        text,  -- support nature -> sup_nature
    cor_nb_dg_lat text,  -- latitude degrees (WGS84)
    cor_nb_mn_lat text,  -- latitude minutes
    cor_nb_sc_lat text,  -- latitude seconds (integer)
    cor_cd_ns_lat text,  -- N / S
    cor_nb_dg_lon text,  -- longitude degrees
    cor_nb_mn_lon text,  -- longitude minutes
    cor_nb_sc_lon text,  -- longitude seconds (integer)
    cor_cd_ew_lon text,  -- E / W
    sup_nm_haut   text,  -- support height (m, decimal comma)
    tpo_id        text,  -- support owner -> sup_proprietaire
    adr_lb_lieu   text,  -- address: place name
    adr_lb_add1   text,
    adr_lb_add2   text,
    adr_lb_add3   text,
    adr_nm_cp     text,  -- postcode
    com_cd_insee  text   -- INSEE commune code
) partition by list (release_id);

create table if not exists raw.sup_station (
    release_id       date not null,
    sta_nm_anfr      text,  -- station id (unique per release)
    adm_id           text,  -- operator -> sup_exploitant
    dem_nm_comsis    text,  -- Cartoradio id
    dte_implantation text,  -- ANFR agreement date at installation (dd/mm/yyyy)
    dte_modif        text,  -- ANFR agreement date of the last technical change
    dte_en_service   text,  -- in-service date of the first emitter
    sta_nm_user      text
) partition by list (release_id);

create table if not exists raw.sup_antenne (
    release_id       date not null,
    sta_nm_anfr      text,  -- station id; key is (sta_nm_anfr, aer_id)
    aer_id           text,  -- antenna id, NOT unique alone: shared antennas repeat it across stations
    tae_id           text,  -- antenna type -> sup_type_antenne
    aer_nb_dimension text,  -- antenna dimension (m, decimal comma)
    aer_fg_rayon     text,  -- D directional / N omnidirectional
    aer_nb_azimut    text,  -- azimuth (degrees) for directional antennas
    aer_nb_alt_bas   text,  -- antenna height above ground on its support (m, decimal comma)
    sup_id           text   -- support the antenna is attached to
) partition by list (release_id);

create table if not exists raw.sup_emetteur (
    release_id     date not null,
    emr_id         text,  -- emitter id
    emr_lb_systeme text,  -- system label (free text, e.g. "LTE 800", "5G NR 3500", "FH")
    sta_nm_anfr    text,  -- station id
    aer_id         text,  -- antenna carrying the emitter (join on sta_nm_anfr + aer_id)
    emr_dt_service text   -- in-service date (dd/mm/yyyy); empty = authorised, not on air
) partition by list (release_id);

create table if not exists raw.sup_bande (
    release_id   date not null,
    sta_nm_anfr  text,  -- station id
    ban_id       text,  -- band id
    emr_id       text,  -- emitter id
    ban_nb_f_deb text,  -- block start (decimal comma, unit in ban_fg_unite)
    ban_nb_f_fin text,  -- block end
    ban_fg_unite text   -- K kHz, M MHz, G GHz
) partition by list (release_id);

-- Reference zip ---------------------------------------------------------------------

create table if not exists raw.sup_nature (
    release_id date not null,
    nat_id     text,
    nat_lb_nom text
) partition by list (release_id);

create table if not exists raw.sup_exploitant (
    release_id date not null,
    adm_id     text,
    adm_lb_nom text
) partition by list (release_id);

create table if not exists raw.sup_proprietaire (
    release_id date not null,
    tpo_id     text,
    tpo_lb     text
) partition by list (release_id);

create table if not exists raw.sup_type_antenne (
    release_id date not null,
    tae_id     text,
    tae_lb     text
) partition by list (release_id);
