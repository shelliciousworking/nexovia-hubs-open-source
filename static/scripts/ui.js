(() => {
    'use strict';

    const SOCIAL_ICON_LABELS = {
        github: 'GitHub',
        youtube: 'YouTube',
        mail: 'Email',
        linkedin: 'LinkedIn',
        instagram: 'Instagram',
        discord: 'Discord',
        x: 'X / Twitter',
        tiktok: 'TikTok',
        spotify: 'Spotify',
        twitch: 'Twitch',
        soundcloud: 'SoundCloud',
        website: 'Website',
        demo: 'Live Demo',
        code: 'Code',
        file: 'File / 3D',
        music: 'Music',
        art: 'Art'
    };

    const SOCIAL_ICONS = {
        github: '<svg viewBox="0 0 24 24" fill="currentColor" aria-hidden="true"><path d="M12 .297c-6.63 0-12 5.373-12 12 0 5.303 3.438 9.8 8.205 11.385.6.113.82-.258.82-.577 0-.285-.01-1.04-.015-2.04-3.338.724-4.042-1.61-4.042-1.61C4.422 18.07 3.633 17.7 3.633 17.7c-1.087-.744.084-.729.084-.729 1.205.084 1.838 1.236 1.838 1.236 1.07 1.835 2.809 1.305 3.495.998.108-.776.417-1.305.76-1.605-2.665-.3-5.466-1.332-5.466-5.93 0-1.31.465-2.38 1.235-3.22-.135-.303-.54-1.523.105-3.176 0 0 1.005-.322 3.3 1.23.96-.267 1.98-.399 3-.405 1.02.006 2.04.138 3 .405 2.28-1.552 3.285-1.23 3.285-1.23.645 1.653.24 2.873.12 3.176.765.84 1.23 1.91 1.23 3.22 0 4.61-2.805 5.625-5.475 5.92.42.36.81 1.096.81 2.22 0 1.606-.015 2.896-.015 3.286 0 .315.21.69.825.57C20.565 22.092 24 17.592 24 12.297c0-6.627-5.373-12-12-12"/></svg>',
        youtube: '<svg viewBox="0 0 24 24" fill="currentColor" aria-hidden="true"><path d="M23.498 6.186a3.016 3.016 0 0 0-2.122-2.136C19.505 3.545 12 3.545 12 3.545s-7.505 0-9.377.505A3.017 3.017 0 0 0 .502 6.186C0 8.07 0 12 0 12s0 3.93.502 5.814a3.016 3.016 0 0 0 2.122 2.136c1.871.505 9.376.505 9.376.505s7.505 0 9.377-.505a3.015 3.015 0 0 0 2.122-2.136C24 15.93 24 12 24 12s0-3.93-.502-5.814zM9.545 15.568V8.432L15.818 12l-6.273 3.568z"/></svg>',
        mail: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><rect x="2" y="4" width="20" height="16" rx="2"/><path d="m22 7-8.97 5.7a1.94 1.94 0 0 1-2.06 0L2 7"/></svg>',
        linkedin: '<svg viewBox="0 0 24 24" fill="currentColor" aria-hidden="true"><path d="M20.447 20.452h-3.554v-5.569c0-1.328-.027-3.037-1.852-3.037-1.853 0-2.136 1.445-2.136 2.939v5.667H9.351V9h3.414v1.561h.046c.477-.9 1.637-1.85 3.37-1.85 3.601 0 4.267 2.37 4.267 5.455v6.286zM5.337 7.433a2.062 2.062 0 0 1-2.063-2.065 2.064 2.064 0 1 1 2.063 2.065zm1.782 13.019H3.555V9h3.564v11.452zM22.225 0H1.771C.792 0 0 .774 0 1.729v20.542C0 23.227.792 24 1.771 24h20.451C23.2 24 24 23.227 24 22.271V1.729C24 .774 23.2 0 22.222 0h.003z"/></svg>',
        instagram: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><rect x="2" y="2" width="20" height="20" rx="5" ry="5"/><path d="M16 11.37A4 4 0 1 1 12.63 8 4 4 0 0 1 16 11.37z"/><line x1="17.5" y1="6.5" x2="17.51" y2="6.5"/></svg>',
        discord: '<svg viewBox="0 0 24 24" fill="currentColor" aria-hidden="true"><path d="M20.317 4.37a19.791 19.791 0 0 0-4.885-1.515.074.074 0 0 0-.079.037c-.21.375-.444.864-.608 1.25a18.27 18.27 0 0 0-5.487 0 12.64 12.64 0 0 0-.617-1.25.077.077 0 0 0-.079-.037A19.736 19.736 0 0 0 3.677 4.37a.07.07 0 0 0-.032.027C.533 9.046-.32 13.58.099 18.057a.082.082 0 0 0 .031.057 19.9 19.9 0 0 0 5.993 3.03.078.078 0 0 0 .084-.028c.462-.63.874-1.295 1.226-1.994a.076.076 0 0 0-.041-.106 13.107 13.107 0 0 1-1.872-.892.077.077 0 0 1-.008-.128 10.2 10.2 0 0 0 .372-.292.074.074 0 0 1 .077-.01c3.928 1.793 8.18 1.793 12.062 0a.074.074 0 0 1 .078.01c.12.098.246.198.373.292a.077.077 0 0 1-.006.127 12.299 12.299 0 0 1-1.873.892.077.077 0 0 0-.041.107c.36.698.772 1.362 1.225 1.993a.076.076 0 0 0 .084.028 19.839 19.839 0 0 0 6.002-3.03.077.077 0 0 0 .032-.054c.5-5.177-.838-9.674-3.549-13.66a.061.061 0 0 0-.031-.028zM8.02 15.33c-1.183 0-2.157-1.085-2.157-2.419 0-1.333.956-2.419 2.157-2.419 1.21 0 2.176 1.096 2.157 2.42 0 1.333-.956 2.418-2.157 2.418zm7.975 0c-1.183 0-2.157-1.085-2.157-2.419 0-1.333.955-2.419 2.157-2.419 1.21 0 2.176 1.096 2.157 2.42 0 1.333-.946 2.418-2.157 2.418z"/></svg>',
        x: '<svg viewBox="0 0 24 24" fill="currentColor" aria-hidden="true"><path d="M18.244 2.25h3.308l-7.227 8.26 8.502 11.24H16.17l-5.214-6.817L4.99 21.75H1.68l7.73-8.835L1.254 2.25H8.08l4.713 6.231zm-1.161 17.52h1.833L7.084 4.126H5.117z"/></svg>',
        tiktok: '<svg viewBox="0 0 24 24" fill="currentColor" aria-hidden="true"><path d="M19.59 6.69a4.83 4.83 0 0 1-3.77-4.25V2h-3.45v13.67a2.89 2.89 0 0 1-5.2 1.74 2.89 2.89 0 0 1 2.31-4.64 2.93 2.93 0 0 1 .88.13V9.4a6.84 6.84 0 0 0-1-.05A6.33 6.33 0 0 0 5 20.1a6.34 6.34 0 0 0 10.86-4.43v-7a8.16 8.16 0 0 0 4.77 1.52v-3.4a4.85 4.85 0 0 1-1-.1z"/></svg>',
        spotify: '<svg viewBox="0 0 24 24" fill="currentColor" aria-hidden="true"><path d="M12 0C5.4 0 0 5.4 0 12s5.4 12 12 12 12-5.4 12-12S18.66 0 12 0zm5.521 17.34c-.24.359-.66.48-1.021.24-2.82-1.74-6.36-2.101-10.561-1.141-.418.122-.779-.179-.899-.539-.12-.421.18-.78.54-.9 4.56-1.021 8.52-.6 11.64 1.32.42.18.479.659.301 1.02zm1.44-3.3c-.301.42-.841.6-1.262.3-3.239-1.98-8.159-2.58-11.939-1.38-.479.12-1.02-.12-1.14-.6-.12-.48.12-1.021.6-1.141C9.6 9.9 15 10.561 18.72 12.84c.361.181.54.78.241 1.2zm.12-3.36C15.24 8.4 8.82 8.16 5.16 9.301c-.6.179-1.2-.181-1.38-.721-.18-.601.18-1.2.72-1.381 4.26-1.26 11.28-1.02 15.72 1.621.539.3.719 1.02.419 1.56-.299.421-1.02.599-1.559.3z"/></svg>',
        twitch: '<svg viewBox="0 0 24 24" fill="currentColor" aria-hidden="true"><path d="M11.571 4.714h1.715v5.143H11.57zm4.715 0H18v5.143h-1.714zM6 0L1.714 4.286v15.428h5.143V24l4.286-4.286h3.428L22.286 12V0zm14.571 11.143l-3.428 3.428h-3.429l-3 3v-3H6.857V1.714h13.714z"/></svg>',
        soundcloud: '<svg viewBox="0 0 24 24" fill="currentColor" aria-hidden="true"><path d="M11.56 8.87V17h8.76c1.46 0 2.68-1.18 2.68-2.65 0-1.4-1.11-2.55-2.51-2.64-.2-2.61-2.38-4.66-5.04-4.66-1.46 0-2.82.63-3.77 1.71-.08.04-.12.08-.12.11zm-1.69.92c-.43 0-.77.35-.77.78v5.66c0 .43.34.77.77.77.42 0 .77-.34.77-.77v-5.66c0-.43-.35-.78-.77-.78zm-2.67 1.48c-.42 0-.77.34-.77.77v4.19c0 .43.35.77.77.77.43 0 .77-.34.77-.77v-4.19c0-.43-.34-.77-.77-.77zm-2.67.98c-.43 0-.77.34-.77.77v3.21c0 .43.34.77.77.77.42 0 .77-.34.77-.77v-3.21c0-.43-.35-.77-.77-.77zm-2.76 1.38c-.43 0-.77.35-.77.78v1.82c0 .43.34.77.77.77.42 0 .77-.34.77-.77v-1.82c0-.43-.35-.78-.77-.78z"/></svg>',
        website: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="12" cy="12" r="10"/><line x1="2" y1="12" x2="22" y2="12"/><path d="M12 2a15.3 15.3 0 0 1 4 10 15.3 15.3 0 0 1-4 10 15.3 15.3 0 0 1-4-10 15.3 15.3 0 0 1 4-10z"/></svg>',
        demo: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M18 13v6a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2h6"/><polyline points="15 3 21 3 21 9"/><line x1="10" y1="14" x2="21" y2="3"/></svg>',
        code: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><polyline points="16 18 22 12 16 6"/><polyline points="8 6 2 12 8 18"/></svg>',
        file: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"/><polyline points="14 2 14 8 20 8"/></svg>',
        music: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M9 18V5l12-2v13"/><circle cx="6" cy="18" r="3"/><circle cx="18" cy="16" r="3"/></svg>',
        art: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="13.5" cy="6.5" r=".5" fill="currentColor"/><circle cx="17.5" cy="10.5" r=".5" fill="currentColor"/><circle cx="8.5" cy="7.5" r=".5" fill="currentColor"/><circle cx="6.5" cy="12.5" r=".5" fill="currentColor"/><path d="M12 2C6.5 2 2 6.5 2 12s4.5 10 10 10c.926 0 1.648-.746 1.648-1.688 0-.437-.18-.835-.437-1.125-.29-.289-.438-.652-.438-1.125a1.64 1.64 0 0 1 1.668-1.668h1.996c3.051 0 5.555-2.503 5.555-5.554C21.965 6.012 17.461 2 12 2z"/></svg>',
        link: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M10 13a5 5 0 0 0 7.54.54l3-3a5 5 0 0 0-7.07-7.07l-1.72 1.71"/><path d="M14 11a5 5 0 0 0-7.54-.54l-3 3a5 5 0 0 0 7.07 7.07l1.71-1.71"/></svg>'
    };

    function renderSocialIcon(iconKey) {
        return SOCIAL_ICONS[iconKey] || SOCIAL_ICONS.link;
    }

    function detectIconFromUrl(url) {
        const u = String(url || '').trim().toLowerCase();
        if (!u) return null;
        if (u.startsWith('mailto:') || /^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(u)) return 'mail';
        let address;
        try { address=new URL(safeUrl(u)); } catch { return null; }
        if(address.protocol!=='https:'||address.port||address.username||address.password)return null;
        const hosts={
            'github.com':'github','www.github.com':'github',
            'youtube.com':'youtube','www.youtube.com':'youtube','m.youtube.com':'youtube','youtu.be':'youtube',
            'linkedin.com':'linkedin','www.linkedin.com':'linkedin',
            'instagram.com':'instagram','www.instagram.com':'instagram',
            'discord.gg':'discord','discord.com':'discord','www.discord.com':'discord',
            'x.com':'x','www.x.com':'x','twitter.com':'x','www.twitter.com':'x',
            'tiktok.com':'tiktok','www.tiktok.com':'tiktok',
            'spotify.com':'spotify','open.spotify.com':'spotify',
            'twitch.tv':'twitch','www.twitch.tv':'twitch',
            'soundcloud.com':'soundcloud','www.soundcloud.com':'soundcloud'
        };
        if(Object.hasOwn(hosts,address.hostname))return hosts[address.hostname];
        return null;
    }

    function esc(str) {
        return String(str == null ? '' : str)
            .replace(/&/g, '&amp;')
            .replace(/</g, '&lt;')
            .replace(/>/g, '&gt;')
            .replace(/"/g, '&quot;')
            .replace(/'/g, '&#39;');
    }

    function portfolioLink(value){
        if(!/^https:\/\/[^/?#]+/i.test(value)||/[\\\x00-\x1f\x7f\u202a-\u202e\u2066-\u2069]/u.test(value))return null;
        if(/[%@\s]/.test(value.slice(8).split(/[/?#]/,1)[0]))return null;
        try{
            const link=new URL(value);
            return link.hostname&&!link.username&&!link.password&&link.port!=='0'&&link.href.length<=2048?link:null;
        }catch{return null;}
    }

    function safeUrl(url) {
        const u = String(url || '').trim();
        if (!u) return '#';
        if (/^http:/i.test(u)) return 'https:' + u.slice(5);
        if (/^[a-z][a-z0-9+.-]*:/i.test(u) && !/^(https:|mailto:|tel:)/i.test(u)) return '#';
        if (/^(https:|mailto:|tel:)/i.test(u)) return u;
        if (/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(u)) return 'mailto:' + u;
        return 'https://' + u;
    }

    const WORKSPACE_ICONS = {
        school: '<path d="M3 21h18M5 21V10l7-6 7 6v11M10 21v-5h4v5M12 9v2"/>',
        star:'<path d="m12 3 2.8 5.7 6.2.9-4.5 4.4 1.1 6.2-5.6-2.9-5.6 2.9 1.1-6.2L3 9.6l6.2-.9L12 3Z"/>',
        search:'<circle cx="10.5" cy="10.5" r="6.5"/><path d="m16 16 4 4"/>',
        left:'<path d="m15 6-6 6 6 6"/>',
        right:'<path d="m9 6 6 6-6 6"/>',
        chat:'<path d="M20.5 11.4a7.9 7.9 0 0 1-8.2 7.6 9 9 0 0 1-3.1-.55L4 20l1.35-4.1A7.2 7.2 0 0 1 4 11.4a7.9 7.9 0 0 1 8.3-7.6 7.9 7.9 0 0 1 8.2 7.6Z"/>',
        inbox:'<path d="m3 13 3-9h12l3 9v7H3zM3 13h5l2 3h4l2-3h5"/>',
        shield:'<path d="M12 22S4 18 4 11V5l8-3 8 3v6c0 7-8 11-8 11Z"/><path d="m9 12 2 2 4-4"/>',
        bell:'<path d="M18 8a6 6 0 0 0-12 0c0 7-3 7-3 9h18c0-2-3-2-3-9M10 21h4"/>',
        key:'<circle cx="8" cy="8" r="5"/><path d="m12 12 9 9m-4-4 3-3"/>',
        storage:'<ellipse cx="12" cy="5" rx="9" ry="3"/><path d="M3 5v14c0 4 18 4 18 0V5M3 12c0 4 18 4 18 0"/>',
        download:'<path d="M12 3v12m-5-5 5 5 5-5M4 16v5h16v-5"/>',
        logout:'<path d="M10 3H4v18h6m4-14 5 5-5 5m-6-5h11"/>',
        grid:'<rect x="3" y="3" width="7" height="7" rx="1"/><rect x="14" y="3" width="7" height="7" rx="1"/><rect x="3" y="14" width="7" height="7" rx="1"/><rect x="14" y="14" width="7" height="7" rx="1"/>',
        heart:'<path d="m12 20-8-8a5 5 0 0 1 8-6 5 5 0 0 1 8 6Z"/>',
        moon:'<path d="M20 14A8 8 0 0 1 10 4a8.5 8.5 0 1 0 10 10Z"/>',
        sun:'<circle cx="12" cy="12" r="4"/><path d="M12 2v3m0 14v3M2 12h3m14 0h3M5 5l2 2m10 10 2 2M5 19l2-2M17 7l2-2"/>',
        book:'<path d="M12 6v14m0-14c-3-3-6-3-9-2v14c3-1 6-1 9 2 3-3 6-3 9-2V4c-3-1-6-1-9 2z"/>',
        student:'<path d="m2 8 10-5 10 5-10 5-10-5Zm4 2v6c3 3 9 3 12 0v-6m4-2v6"/>',
        plus:'<path d="M12 5v14M5 12h14"/>',
        recorder:'<rect x="7" y="2" width="10" height="20" rx="4"/><path d="M10 6h4m-4 3h4"/><circle cx="12" cy="16" r="2"/>',
        'server-pulse':'<rect x="2" y="3" width="20" height="5" rx="2"/><path d="M7 15H4a2 2 0 0 1-2-2v-1a2 2 0 0 1 2-2h16a2 2 0 0 1 2 2v1a2 2 0 0 1-2 2h-2M6 5.5h1M2 19h5l2-4 3 6 3-4h7"/>',
        coin:'<circle cx="12" cy="12" r="9"/><path d="M16 8.6c-1.5-1.7-4.1-1.7-5.7 0-1.6 1.8-1.6 5 0 6.8 1.6 1.7 4.2 1.7 5.7 0M7.5 10.7h7m-7 2.6h6"/>',
        banknote:'<rect x="2" y="5" width="20" height="14" rx="2"/><circle cx="12" cy="12" r="3"/><path d="M5 10c1 0 2-1 2-2m10 8c0-1 1-2 2-2"/>',
        'card-pay':'<rect x="2" y="5" width="20" height="14" rx="2"/><path d="M2 10h20M6 15h4"/>',
        server:'<rect x="2" y="3" width="20" height="5" rx="2"/><rect x="2" y="10" width="20" height="5" rx="2"/><rect x="2" y="17" width="20" height="5" rx="2"/><path d="M6 5.5h1m-1 7h1m-1 7h1"/>',
        maintenance:'<rect x="2" y="3" width="20" height="5" rx="2"/><path d="M12 15H4a2 2 0 0 1-2-2v-1a2 2 0 0 1 2-2h10M11 22H4a2 2 0 0 1-2-2v-1a2 2 0 0 1 2-2h6M6 5.5h1m-1 7h1m-1 7h1m14-4a4.5 4.5 0 1 0 .1 4.5M21 12v4h-4"/>',
        gear:'<path d="m10 3-.5 2.4-1.6.9-2.3-.8-1.8 3.1 1.8 1.6v1.9l-1.8 1.6 1.8 3.1 2.3-.8 1.6.9.5 2.4h3.6l.5-2.4 1.6-.9 2.3.8 1.8-3.1-1.8-1.6v-1.9l1.8-1.6-1.8-3.1-2.3.8-1.6-.9L13.6 3z"/><circle cx="11.8" cy="11.2" r="3"/>',
        terminal:'<rect x="3" y="4" width="18" height="16" rx="3"/><path d="m7 9 3 3-3 3m6 0h4"/>',
        filters:'<path d="M4 7h3m4 0h9M4 12h9m4 0h3M4 17h5m4 0h7"/><circle cx="9" cy="7" r="2"/><circle cx="15" cy="12" r="2"/><circle cx="11" cy="17" r="2"/>',
        sort:'<path d="M4 6h16M4 12h11M4 18h6"/>',
        check:'<path d="m5 12 4 4L19 6"/>',
        archive:'<rect x="3" y="4" width="18" height="4" rx="1"/><path d="M5 8v12h14V8m-9 4h4"/>',
        edit:'<path d="m14 5 5 5M4 20l5-1L21 7l-4-4L5 15z"/>',
        expand:'<path d="M14 4h6v6m0-6-6 6M10 20H4v-6m0 6 6-6"/>',
        close:'<path d="m6 6 12 12M18 6 6 18"/>',
        reset:'<path d="M3 11a9 9 0 1 1 2 7M3 5v6h6"/>',
        person:'<circle cx="12" cy="8" r="3"/><path d="M5 21v-2a7 7 0 0 1 14 0v2"/>',
        art:'<path d="M21 11a9 9 0 1 0-9 10h1a2 2 0 0 0 1.3-3.5 1.5 1.5 0 0 1 1-2.6H17a4 4 0 0 0 4-3.9Z"/><g fill="currentColor" stroke="none"><circle cx="7" cy="12" r="1.15"/><circle cx="9" cy="7.5" r="1.15"/><circle cx="14" cy="6.8" r="1.15"/><circle cx="17.5" cy="10" r="1.15"/></g>',
        tools:'<path d="M13 7a5 5 0 0 0-5-4l2 3-4 4-3-2a5 5 0 0 0 6 5l8 8 4-4-8-8Z"/>',
        image:'<rect x="3" y="4" width="18" height="16" rx="2"/><circle cx="9" cy="9" r="1.5"/><path d="m4 17 5-4 3 2 4-5 5 6"/>',
        video:'<rect x="3" y="5" width="18" height="14" rx="2"/><path d="m10 9 5 3-5 3z"/>',
        stats:'<path d="M4 4v16h16M8 16v-3m4 3V9m4 7V6"/>',
        globe:'<circle cx="12" cy="12" r="9"/><ellipse cx="12" cy="12" rx="4" ry="9"/><path d="M3 12h18"/>',
        clock:'<circle cx="12" cy="12" r="9"/><path class="clock-hour" d="M12 12V8"/><path class="clock-minute" d="M12 12V5.5"/>',
        chevron:'<path d="m6 9 6 6 6-6"/>',
        up:'<path d="m6 15 6-6 6 6"/>',
        trash:'<path d="M3 6h18M9 6V3h6v3m4 0-1 14H6L5 6m5 4v6m4-6v6"/>',
        attach:'<path d="m8 13 6-6a3 3 0 0 1 4 4l-8 8a5 5 0 0 1-7-7l9-9"/>',
        lock:'<rect x="5" y="10" width="14" height="11" rx="2"/><path d="M8 10V6a4 4 0 0 1 8 0v4"/>',
        unlock:'<rect x="5" y="10" width="14" height="11" rx="2"/><path d="M8 10V6a4 4 0 0 1 8 0"/>',
        issues:'<path d="M12 7v7m0 4h.01M7 6q-5 6 0 12m10-12q5 6 0 12M3 3q-5 9 0 18M21 3q5 9 0 18"/>',
        bug:'<rect x="2" y="3" width="20" height="18" rx="3"/><path d="M2 8h20m-16 3 3 3-3 3m9-6v4m0 3h.01"/>',
        eye:'<path d="M2 12s4-7 10-7 10 7 10 7-4 7-10 7S2 12 2 12Z"/><circle cx="12" cy="12" r="3"/>',
        eyeoff:'<path d="M3 3l18 18M2 12s4-7 10-7 10 7 10 7-4 7-10 7S2 12 2 12Z"/>',
        more:'<path d="M5 12h.01m7 0h.01m7 0h.01" stroke-width="3"/>',
        gantt:'<rect x="3" y="4" width="18" height="16" rx="2"/><path d="M6 8h7m-4 4h8m-4 4h5"/>',
        spreadsheet:'<rect x="3" y="3" width="18" height="18" rx="2"/><path d="M3 9h18M3 15h18M10 3v18"/>',
        folder:'<path d="M3 6h7l2 3h9v12H3Z"/>',
        users:'<circle cx="9" cy="7" r="3"/><path d="M2 21v-3a7 7 0 0 1 14 0v3M16 4a3 3 0 0 1 0 6M18 14a5 5 0 0 1 4 5v2"/>',
        case:'<rect x="3" y="7" width="18" height="14" rx="2"/><path d="M8 7V4h8v3M3 13h18"/>',
        music:'<path d="M9 18V5l12-2v13M9 9l12-2"/><ellipse cx="6" cy="18" rx="3" ry="2"/><ellipse cx="18" cy="16" rx="3" ry="2"/>',
        clipboard:'<rect x="5" y="5" width="14" height="16" rx="2"/><path d="M9 5V3h6v2M9 11h6m-6 4h6"/>',
        file:'<path d="M5 2h9l5 5v15H5zM14 2v6h5M8 12h8m-8 4h8"/>'
    };

    // All clock faces share two angles, including icons inserted after page load.
    let clockTimer;
    function syncClocks(){
        clearTimeout(clockTimer);
        if(document.hidden)return;
        const now=new Date();
        const minute=now.getMinutes();
        const style=document.documentElement.style;
        style.setProperty('--nx-minute',minute*6+'deg');
        style.setProperty('--nx-hour',((now.getHours()%12)*30+minute/2)+'deg');
        clockTimer=setTimeout(syncClocks,60000-now.getSeconds()*1000-now.getMilliseconds());
    }
    function workspaceIcon(key) {
        if(key==='clock' && clockTimer===undefined){
            document.addEventListener('visibilitychange',syncClocks);
            window.addEventListener('pageshow',syncClocks);
            clockTimer=null;
            syncClocks();
        }
        return '<svg class="nav-outline-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">'+(WORKSPACE_ICONS[key] || WORKSPACE_ICONS.file)+'</svg>';
    }

    // Search only. Never use approximate results to select an identity or authorize an action.
    const foldSearch=value=>String(value??'').normalize('NFD').replace(/\p{M}/gu,'').toLowerCase();
    function nearWord(term,word){
        if(word.length<term.length-1)return false;
        let i=0;
        while(i<term.length && word[i]===term[i])i++;
        if(i===term.length)return true;
        const tail=term.slice(i+1);
        // Keep short queries close to whole words. Longer queries can match a prefix.
        const fits=(offset,rest)=>word.startsWith(rest,offset)&&(term.length>=5||offset+rest.length===word.length);
        return fits(i+1,tail)||fits(i,tail)||fits(i+1,term.slice(i))||
            (term[i]===word[i+1]&&term[i+1]===word[i]&&fits(i+2,term.slice(i+2)));
    }
    function searchRank(query,value,normalized=false){
        const text=normalized?value:foldSearch(value);
        let score=0,words;
        for(const term of foldSearch(query).trim().split(/\s+/)){
            if(text.includes(term))continue;
            if(!/^\p{L}{4,48}$/u.test(term))return Infinity;
            words??=text.match(/[\p{L}\p{N}]+/gu)||[];
            if(!words.some(word=>nearWord(term,word)))return Infinity;
            score++;
        }
        return score;
    }
    function rankedSearch(items,query,getText){
        if(!query.trim())return items;
        return items.map(item=>[item,searchRank(query,getText(item))]).filter(([,rank])=>Number.isFinite(rank))
            .sort((a,b)=>a[1]-b[1]).map(([item])=>item);
    }

    function colorContrast(hex) {
        const color=/^#[0-9a-f]{6}$/i.test(hex) ? hex : '#3A6B7C';
        const [r,g,b]=color.slice(1).match(/../g).map(channel=>{
            const value=parseInt(channel,16)/255;
            return value<=.04045?value/12.92:((value+.055)/1.055)**2.4;
        });
        const luminance=.2126*r+.7152*g+.0722*b;
        const dark=(luminance+.05)/.05, light=1.05/(luminance+.05);
        return dark>=light
            ? {ink:'#000000',halo:'rgba(255,255,255,.32)',ratio:dark}
            : {ink:'#ffffff',halo:'rgba(0,0,0,.60)',ratio:light};
    }

    const professionOptions = new WeakMap();
    document.addEventListener('input', event => {
        const search = event.target;
        if (!search.matches('[data-profession-search]')) return;
        const picker = search.closest('.profession-picker');
        const list = picker.querySelector('select');
        if (!professionOptions.has(list)) professionOptions.set(list, list.cloneNode(true));
        const catalog = professionOptions.get(list).cloneNode(true);
        const selected = list.value;
        const query = search.value.trim().toLowerCase();
        for (const option of catalog.options) {
            const group = option.closest('optgroup')?.label || '';
            option.hidden = !Number.isFinite(searchRank(query,option.text+' '+group));
        }
        catalog.querySelectorAll('option[hidden]').forEach(option => option.remove());
        catalog.querySelectorAll('optgroup').forEach(group => {
            if (!group.children.length) group.remove();
        });
        list.replaceChildren(...catalog.children);
        list.value = selected;
        picker.querySelector('[data-profession-status]').textContent = list.options.length ? '' : 'No professions found. Clear the search to choose Other.';
    });

    window.PortfolioUI = Object.freeze({portfolioLink,searchRank,rankedSearch,SOCIAL_ICON_LABELS, renderSocialIcon, detectIconFromUrl, esc, safeUrl, workspaceIcon, colorContrast});
})();

// Finish one swing even if the pointer leaves and comes back.
(() => {
    const moving=new WeakSet();
    function swing(event){
        const button=event.target.closest?.('button,.btn');
        if(!button||button.disabled||button.contains(event.relatedTarget)||moving.has(button))return;
        const icon=button.querySelector('.ui-icon svg,svg:not(.spinner)');
        if(!icon?.animate||matchMedia('(prefers-reduced-motion: reduce)').matches)return;
        moving.add(button);
        const motion=icon.animate([0,-9,7,-3,0].map(angle=>({transform:'rotate('+angle+'deg)',transformOrigin:'center'})),{duration:480,easing:'ease-in-out'});
        motion.onfinish=motion.oncancel=()=>moving.delete(button);
    }
    document.addEventListener('pointerover',swing);
    document.addEventListener('focusin',swing);
})();
