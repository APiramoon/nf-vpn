//go:build windows

package main

import (
	"errors"
	"net"
	"os"
	"path/filepath"
	"time"
	"unsafe"

	"golang.org/x/sys/windows"
	"golang.org/x/sys/windows/svc"
)

func svcDataDir() string {
	d := os.Getenv("ProgramData")
	if d == "" {
		d = `C:\ProgramData`
	}
	return filepath.Join(d, "NFVPN")
}

func sdAttr(sddl string) (*windows.SecurityAttributes, error) {
	sd, err := windows.SecurityDescriptorFromString(sddl)
	if err != nil {
		return nil, err
	}
	sa := &windows.SecurityAttributes{SecurityDescriptor: sd}
	sa.Length = uint32(unsafe.Sizeof(*sa))
	return sa, nil
}

// prepareDataDir: a fresh folder only SYSTEM / Administrators can change (anything a user may have put there
// beforehand is removed).
func prepareDataDir(dir string) error {
	sa, err := sdAttr("O:SYD:P(A;OICI;FA;;;SY)(A;OICI;FA;;;BA)(A;;0x1200a9;;;AU)")
	if err != nil {
		return err
	}
	for i := 0; i < 5; i++ {
		_ = os.RemoveAll(dir)
		p, _ := windows.UTF16PtrFromString(dir)
		err = windows.CreateDirectory(p, sa)
		if err == nil {
			return nil
		}
		time.Sleep(200 * time.Millisecond)
	}
	return err
}

// writeKey: readable by local accounts (so the window can use the service), changeable only by SYSTEM / admins.
func writeKey(path, key string) error {
	sa, err := sdAttr("O:SYD:P(A;;FA;;;SY)(A;;FA;;;BA)(A;;FR;;;AU)")
	if err != nil {
		return err
	}
	p, _ := windows.UTF16PtrFromString(path)
	h, err := windows.CreateFile(p, windows.GENERIC_WRITE, 0, sa, windows.CREATE_NEW, windows.FILE_ATTRIBUTE_NORMAL, 0)
	if err != nil {
		return err
	}
	defer windows.CloseHandle(h)
	var n uint32
	return windows.WriteFile(h, []byte(key), &n, nil)
}

// ifaceBytes: bytes received / sent on the tunnel adapter.
func ifaceBytes(name string) (uint64, uint64) {
	ni, err := net.InterfaceByName(name)
	if err != nil {
		return 0, 0
	}
	row := windows.MibIfRow2{InterfaceIndex: uint32(ni.Index)}
	if windows.GetIfEntry2Ex(windows.MibIfEntryNormal, &row) != nil {
		return 0, 0
	}
	// download = what comes out of the tunnel to programs (adapter "in"), upload = what programs send into it
	return row.InOctets, row.OutOctets
}

type svcHandlerT struct{}

func (svcHandlerT) Execute(args []string, req <-chan svc.ChangeRequest, st chan<- svc.Status) (bool, uint32) {
	st <- svc.Status{State: svc.StartPending}
	stop := make(chan struct{})
	errc := make(chan error, 1)
	go func() { errc <- svcServe(stop) }()
	st <- svc.Status{State: svc.Running, Accepts: svc.AcceptStop | svc.AcceptShutdown}
	for {
		select {
		case err := <-errc:
			logf("service: %v", err)
			return true, 1
		case c := <-req:
			switch c.Cmd {
			case svc.Interrogate:
				st <- c.CurrentStatus
			case svc.Stop, svc.Shutdown:
				st <- svc.Status{State: svc.StopPending}
				close(stop)
				time.Sleep(300 * time.Millisecond)
				return false, 0
			}
		}
	}
}

func runService() error {
	if ok, _ := svc.IsWindowsService(); !ok {
		return errors.New("not started by the service manager")
	}
	return svc.Run(svcName, svcHandlerT{})
}
