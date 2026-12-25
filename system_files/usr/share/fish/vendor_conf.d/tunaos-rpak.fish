# Route interactive `flatpak install|update|upgrade` through rpak (tunaOS#4115).
# Everything else stays stock flatpak, as in /etc/profile.d/tunaos-rpak.sh.
if status is-interactive; and command -sq rpak
    function flatpak --wraps=flatpak
        switch "$argv[1]"
            case install update upgrade
                rpak $argv
            case '*'
                command flatpak $argv
        end
    end
end
